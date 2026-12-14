"""Tests for the hosted demo's HTTP API (hosted/index.py) with a fake retriever and LLM; no network."""

import asyncio
import dataclasses
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

HOSTED = Path(__file__).resolve().parent.parent / "hosted"
sys.path.insert(0, str(HOSTED))

import index as hosted  # noqa: E402
from divrag.answer import NOT_FOUND  # noqa: E402
from divrag.config import load_settings  # noqa: E402
from divrag.divisions import ALL, Division, Document  # noqa: E402
from divrag.index_file import Hit, IndexFile  # noqa: E402
from divrag.llm import BUSY, OPENAI_URL, TOO_SLOW, Completion, LLMError, client_from_settings  # noqa: E402
from divrag.timing import STEPS  # noqa: E402

UAM = "20220713 NCDOT UAM Ver 2-0.pdf"
TMP = "TMP Design Manual (Combined, No Links).pdf"
SECRET = "sk-or-test-secret"
# Public government hosts the divisions' documents may come from (DAR-621 added FHWA
# publications and CFR parts from govinfo next to the NCDOT manuals); citations link there.
PUBLIC_DOCUMENT_HOSTS = {
    "connect.ncdot.gov", "www.ncdot.gov", "highways.dot.gov", "www.fhwa.dot.gov", "ops.fhwa.dot.gov",
    "safety.fhwa.dot.gov", "mutcd.fhwa.dot.gov", "flh.fhwa.dot.gov", "www.govinfo.gov", "www.ecfr.gov",
}


class _FakeRetriever:
    reranker = None

    def __init__(self):
        self.divisions = []
        self.sources = []
        self.questions = []
        self.parts = []
        self.printed_page = None  # set to the number printed on the hit's page (DAR-654)

    def retrieve(self, question, division, k=5, timer=None, candidates=None, sources=None, parts=()):
        self.divisions.append(division)
        self.sources.append(sources)
        self.questions.append(question)
        self.parts.append(list(parts))
        if timer is not None:
            with timer.step("embed"):
                pass
            with timer.step("search"):
                pass
        text = "Any work within 5 feet of the edge of any travel lane shall require a lane closure."
        chunk = {"text": text, "source": UAM, "page": 126, "division": division,
                 "section": "3.6.4.1 Lane and Road Closures"}
        if self.printed_page is not None:
            chunk["printed_page"] = self.printed_page
        return [Hit(2.0, chunk)]

    def retrieve_across(self, question, divisions, k=5, timer=None, merged=40, sources=None, parts=()):
        """An "All divisions" search (DAR-666): one Utilities hit and one Work Zone hit, recorded as division "*all*"."""
        self.across = list(divisions)
        self.divisions.append("*all*")
        self.sources.append(sources)
        self.questions.append(question)
        if timer is not None:
            with timer.step("embed"):
                pass
            with timer.step("search"):
                pass
        return [Hit(2.0, {"text": "Any work within 5 feet of the edge of any travel lane shall require a lane closure.",
                          "source": UAM, "page": 126, "division": "utilities", "section": "3.6.4.1"}),
                Hit(1.0, {"text": "A lane closure needs a 500 ft taper.", "source": TMP, "page": 37,
                          "division": "wztc", "section": "3.2"})]

    def with_following(self, hits, top=2):
        return hits

    def with_next_page(self, hits):
        return hits

    def as_passages(self, hits):
        return hits


class _FakeLLM:
    """Replies with `reply` (a text or an exception); a list of replies is replayed one per call."""

    def __init__(self, reply):
        self.reply = reply
        self.messages = None
        self.calls = 0

    def _next(self, messages):
        self.messages = messages
        self.calls += 1
        reply = self.reply[min(self.calls, len(self.reply)) - 1] if isinstance(self.reply, list) else self.reply
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def complete(self, messages, models=None):
        return Completion(self._next(messages), models[0] if models else "test/model:free")

    def retry_models(self, used):
        return ["test/second:free"]

    def complete_stream(self, messages, models=None):
        return _FakeStream(self, messages, models[0] if models else "test/model:free")


class _FakeStream:
    """The reply word by word, as OpenRouterClient.complete_stream hands it over."""

    def __init__(self, llm, messages, model):
        self._llm, self._messages, self.model, self.text = llm, messages, model, ""

    def __aiter__(self):
        return self._pieces()

    async def _pieces(self):
        reply = self._llm._next(self._messages)
        for word in re.findall(r"\S+\s*", reply):
            yield word
        self.text = reply.strip()


@pytest.fixture
def api(monkeypatch):
    retriever = _FakeRetriever()
    llm = _FakeLLM("Within 5 feet of the travel lane on an undivided facility [1].")
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, openrouter_api_key=SECRET))
    # rerank off as the fake retriever has no reranker, so the stream doesn't list a rerank step.
    monkeypatch.setattr(hosted.runtime, "settings", dataclasses.replace(hosted.runtime.settings, rerank=False))
    monkeypatch.setattr(hosted.runtime, "retriever", lambda: retriever)
    monkeypatch.setattr(hosted, "_make_llm", lambda: llm)
    monkeypatch.setattr(hosted, "limiter", hosted._RateLimiter(100))
    return TestClient(hosted.app), retriever, llm


def _ask(client, question="When is a lane closure required?", asker="wztc", target="utilities"):
    return client.post("/api/ask", json={"question": question, "asker": asker, "target": target})


def test_cross_division_answer_cites_document_page_and_url(api):
    client, retriever, llm = api

    response = _ask(client)

    assert response.status_code == 200
    data = response.json()
    assert data["refused"] is False
    assert data["answer"].endswith("[1].")
    assert data["asker"]["id"] == "wztc" and data["target"]["id"] == "utilities"
    (source,) = data["sources"]
    assert source["title"].startswith("Utilities Accommodation Manual")
    assert source["page"] == 126
    assert source["section"] == "3.6.4.1 Lane and Road Closures"
    assert source["url"] == (
        "https://connect.ncdot.gov/municipalities/Utilities/UtilitiesDocuments/20220713%20NCDOT%20UAM%20Ver%202-0.pdf#page=126"
    )
    assert retriever.divisions == ["utilities"]  # only the asked division was searched
    assert "Work Zone Traffic Control" in llm.messages[0]["content"]  # the asker frames the answer
    assert SECRET not in response.text


def test_every_answer_reports_each_step_in_ms_and_logs_one_line(api, caplog):
    client, _, llm = api

    with caplog.at_level("INFO", logger="hosted"):
        answered = _ask(client).json()
        llm.reply = NOT_FOUND
        refused = _ask(client).json()

    for data in (answered, refused):
        timing = data["timing_ms"]
        assert list(timing) == list(STEPS) + ["retrieval", "total", "faq"]
        assert all(isinstance(ms, int) and ms >= 0 for ms in timing.values())
        assert timing["total"] >= timing["retrieval"]
        assert data["model"] == "test/model:free" and data["retried"] is False
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ask ")]
    assert len(lines) == 2
    assert all("model=test/model:free" in line and " embed=" in line and " rerank=" in line and " total=" in line
               for line in lines)


def test_refusal_has_a_clear_message_and_no_sources(api):
    client, _, llm = api
    llm.reply = NOT_FOUND

    data = _ask(client, "What is the hourly rate for law enforcement?").json()

    assert data["refused"] is True
    assert data["sources"] == []
    assert data["answer"].startswith("I couldn't find an answer to that in the Utilities documents")


def test_rate_limited_model_returns_friendly_429(api):
    client, _, llm = api
    llm.reply = LLMError(BUSY, status=429, detail="upstream said no")

    response = _ask(client)

    assert response.status_code == 429
    assert response.json() == {"error": BUSY}


def test_answer_that_outlasts_the_time_budget_returns_a_friendly_504(api, monkeypatch):
    client, _, llm = api

    async def never_answers(messages):
        await asyncio.sleep(30)

    llm.complete = never_answers
    monkeypatch.setattr(hosted, "MIN_ANSWER_SECONDS", 0.05)
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, request_budget_seconds=0.0))

    response = _ask(client)

    assert response.status_code == 504
    assert response.json() == {"error": TOO_SLOW}


@pytest.mark.parametrize("body,status", [
    ({"question": "x" * 501, "asker": "wztc", "target": "utilities"}, 400),
    ({"question": "  ", "asker": "wztc", "target": "utilities"}, 400),
    ({"question": "Is this ok?", "asker": "wztc", "target": "finance"}, 400),
    ({"question": "x" * 6000, "asker": "wztc", "target": "utilities"}, 422),
    ({"question": "Is this ok?", "asker": "wztc", "target": "utilities", "documents": ["TMP Design Manual (Combined, No Links).pdf"]}, 400),
    ({"question": "Is this ok?", "asker": "wztc", "target": "utilities", "documents": []}, 400),
    ({"question": "Is this ok?", "asker": "wztc", "target": "utilities", "history": [{"question": "q", "answer": "a"}] * 7}, 422),
])
def test_invalid_requests_are_rejected_before_any_search(api, body, status):
    client, retriever, _ = api
    assert client.post("/api/ask", json=body).status_code == status
    assert retriever.divisions == []


def test_per_client_rate_limit(api, monkeypatch):
    client, _, _ = api
    monkeypatch.setattr(hosted, "limiter", hosted._RateLimiter(2))
    statuses = [_ask(client).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


def test_missing_api_key_is_reported_without_details(api, monkeypatch):
    client, _, _ = api
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, openrouter_api_key=None))
    response = _ask(client)
    assert response.status_code == 503
    assert "OPENROUTER" not in response.text


def test_page_divisions_and_health_expose_no_secrets(api, monkeypatch, tmp_path):
    client, _, _ = api
    (tmp_path / "index.html").write_text("<!doctype html><title>Cross-Division Q&amp;A</title>", encoding="utf-8")
    monkeypatch.setattr(hosted, "PUBLIC_DIR", tmp_path)  # the built page, wherever the tests run
    page = client.get("/")
    divisions = client.get("/api/divisions").json()
    health = client.get("/api/health").json()

    assert page.status_code == 200 and "<title>" in page.text
    assert [d["id"] for d in divisions["divisions"]] == ["wztc", "utilities", "tmsd"]
    assert all(d["examples"] and d["documents"] for d in divisions["divisions"])
    urls = [urlsplit(doc["url"]) for d in divisions["divisions"] for doc in d["documents"]]
    assert all(u.scheme == "https" and u.hostname in PUBLIC_DOCUMENT_HOSTS for u in urls)
    assert health["llm_configured"] is True
    assert health["keyword_search"] is True  # the committed index ships bm25.npz
    # The retrieval settings (DAR-657), so a deployment's ranking can be read off its health check.
    assert (health["page_aggregation"], health["max_chunks_per_page"], health["max_chunks_per_document"]) == ("off", 2, 0)
    assert (health["rrf_k"], health["fusion_weights"], health["bm25_k1"], health["bm25_b"]) == (60, [1.0, 1.0], 1.2, 0.75)
    assert health["index_bm25"] == {"k1": 1.2, "b": 0.75}  # what the committed bm25.npz was built with
    assert health["cpus"]["cpu_count"] >= 1
    assert all(m.endswith(":free") for m in health["llm_models"])
    for text in (page.text, str(divisions), str(health)):
        assert SECRET not in text


def test_warm_loads_the_models_and_divisions_does_not(api, monkeypatch):
    client, _, _ = api
    loads = []
    monkeypatch.setattr(hosted.runtime, "retriever", lambda: loads.append(1))

    client.get("/api/divisions")
    assert loads == []
    response = client.post("/api/warm")

    assert response.status_code == 200 and response.json()["ready"] is True
    assert loads == [1]


def test_failed_warm_up_reports_not_ready_without_details(api, monkeypatch):
    client, _, _ = api

    def broken():
        raise RuntimeError("model file missing at /var/task/models")

    monkeypatch.setattr(hosted.runtime, "retriever", broken)
    response = client.post("/api/warm")

    assert response.status_code == 503
    assert response.json() == {"ready": False}


def test_no_cors_headers_for_other_origins_by_default(api):
    client, _, _ = api
    response = client.get("/api/divisions", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_only_the_targets_ticked_documents_are_searched_and_history_is_accepted(api):
    client, retriever, _ = api
    body = {"question": "When is a lane closure required?", "asker": "wztc", "target": "utilities",
            "documents": [UAM, "TMP Design Manual (Combined, No Links).pdf", UAM],
            "history": [{"question": "Who pays for a detour?", "answer": "The encroaching party [1]."}]}

    response = client.post("/api/ask", json=body)

    assert response.status_code == 200
    assert retriever.sources == [[UAM]]  # the other division's manual is dropped, duplicates too
    _ask(client)
    assert retriever.sources[-1] is None  # no list: every document of the target


def test_a_follow_ups_history_reaches_the_search_and_the_prompt(api):
    client, retriever, llm = api
    history = [{"question": f"Earlier question {n}?", "answer": f"Earlier answer {n} [1]."} for n in range(1, 6)]
    body = {"question": "And within 5 feet of the lane?", "asker": "wztc", "target": "utilities", "history": history}

    response = client.post("/api/ask", json=body)

    assert response.status_code == 200 and response.json()["refused"] is False
    assert retriever.questions == ["Earlier question 5? And within 5 feet of the lane?"]
    # Searched with the previous question and alone (DAR-744).
    assert retriever.parts == [["Earlier question 5? And within 5 feet of the lane?", "And within 5 feet of the lane?"]]
    user = llm.messages[1]["content"]
    # Five turns arrived; only the last three are used.
    assert [n for n in range(1, 6) if f"Earlier question {n}?" in user] == [3, 4, 5]
    assert "Earlier answer 5." in user and user.rstrip().endswith("Question: And within 5 feet of the lane?")
    assert "8. The earlier conversation" in llm.messages[0]["content"]


def test_a_question_without_history_is_searched_as_asked(api):
    client, retriever, llm = api

    _ask(client, "When is a lane closure required?")

    assert retriever.questions == ["When is a lane closure required?"] and retriever.parts == [[]]
    assert "Earlier" not in llm.messages[1]["content"]


def test_divisions_name_each_documents_file_for_the_documents_filter(api):
    client, _, _ = api
    documents = {d["id"]: d["documents"] for d in client.get("/api/divisions").json()["divisions"]}
    assert documents["utilities"][0]["file"] == UAM


def _small_index(counts):
    """An index with counts[(division, source)] chunks of each document; search is never called."""
    chunks = [{"text": "t", "source": source, "page": 1, "section": "", "division": division}
              for (division, source), n in counts.items() for _ in range(n)]
    return IndexFile("test-model", chunks, np.zeros((len(chunks), 4), dtype=np.float32))


@pytest.fixture
def small_index(monkeypatch):
    index = _small_index({("utilities", UAM): 3, ("wztc", TMP): 2})
    monkeypatch.setattr(hosted.runtime, "index", index)
    return index


def test_divisions_count_the_passages_of_each_document_and_division(api, small_index):
    client, _, _ = api

    divisions = {d["id"]: d for d in client.get("/api/divisions").json()["divisions"]}

    assert divisions["utilities"]["passages"] == 3 and divisions["wztc"]["passages"] == 2
    uam = next(doc for doc in divisions["utilities"]["documents"] if doc["file"] == UAM)
    assert uam["passages"] == 3 and uam["title"] and uam["url"]
    assert next(doc for doc in divisions["wztc"]["documents"] if doc["file"] == TMP)["passages"] == 2
    # The other documents have no chunks in this small index.
    assert sum(doc["passages"] for doc in divisions["utilities"]["documents"]) == 3


def test_every_listed_document_has_passages_in_the_committed_index(api):
    # A document added to divisions.py without rerunning prototype.ingest would show "0 passages"
    # and, ticked alone, make every question search nothing.
    client, _, _ = api

    for division in client.get("/api/divisions").json()["divisions"]:
        assert all(doc["passages"] > 0 for doc in division["documents"]), division["id"]
        assert division["passages"] == sum(doc["passages"] for doc in division["documents"]), division["id"]


def test_every_reply_says_how_many_documents_and_passages_were_searched(api, small_index):
    client, _, llm = api

    answered = _ask(client).json()
    ticked = client.post("/api/ask", json={"question": "When is a lane closure required?", "asker": "wztc",
                                           "target": "utilities", "documents": [UAM, TMP]}).json()
    llm.reply = NOT_FOUND
    refused = _ask(client).json()

    # Never the asker's (wztc) 2 passages; TMP is not a Utilities document, so ticking it searches only the UAM.
    everything = len(hosted.BY_ID["utilities"].documents)
    assert answered["searched"] == refused["searched"] == {"documents": everything, "passages": 3}
    assert ticked["searched"] == {"documents": 1, "passages": 3}
    assert refused["refused"] is True


def test_searched_counts_only_the_ticked_documents(monkeypatch):
    monkeypatch.setattr(hosted.runtime, "index", _small_index({("utilities", UAM): 3, ("utilities", "Permits.pdf"): 4,
                                                               ("wztc", TMP): 2}))
    division = Division("utilities", "Utilities", "NCDOT Utilities Unit",
                        (Document(UAM, "UAM", "https://x/uam.pdf"), Document("Permits.pdf", "Permits", "https://x/p.pdf")))

    assert hosted._searched(division, None) == {"documents": 2, "passages": 7}
    assert hosted._searched(division, ["Permits.pdf"]) == {"documents": 1, "passages": 4}


def test_the_page_says_how_to_build_it_when_public_is_missing(api, monkeypatch, tmp_path):
    # public/ is the React build's output (DAR-634); a fresh checkout has none until `npm run build`.
    client, _, _ = api
    monkeypatch.setattr(hosted, "PUBLIC_DIR", tmp_path / "public")
    response = client.get("/")
    assert response.status_code == 503 and "npm run build" in response.text


# POST /api/ask/stream (DAR-629)

def _stream(client, question="When is a lane closure required?", asker="wztc", target="utilities"):
    return client.post("/api/ask/stream", json={"question": question, "asker": asker, "target": target})


def _events(response):
    """[(event, data)] of a server-sent event stream."""
    events = []
    for block in response.text.split("\n\n"):
        if block.strip():
            fields = dict(line.split(": ", 1) for line in block.split("\n"))
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def _order(events):
    """The events as "read:start", "delta", "done", ..."""
    return [f"{data['id']}:{data['status']}" if event == "step" else event for event, data in events]


# What the stream lists first without a reranker (the api fixture): every step expected to run, not started.
PENDING = ["read:pending", "search:pending", "write:pending", "check:pending"]


def test_a_streamed_answer_sends_the_steps_and_the_text_as_they_happen_then_the_same_answer_as_ask(api, caplog):
    client, retriever, _ = api

    with caplog.at_level("INFO", logger="hosted"):
        response = _stream(client)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache" and response.headers["x-accel-buffering"] == "no"
    events = _events(response)
    order = _order(events)
    written = order.index("write:done")
    assert order[:9] == PENDING + ["read:start", "read:done", "search:start", "search:done", "write:start"]
    assert set(order[9:written]) == {"delta"} and written - 9 > 1  # the text in pieces, while it is written
    assert order[written:] == ["write:done", "check:start", "check:done", "done"]
    # The citation comes with the checked answer: the prompt's numbers are renumbered.
    assert "".join(data["text"] for event, data in events if event == "delta") == (
        "Within 5 feet of the travel lane on an undivided facility.")

    labels = {data["id"]: data["label"] for event, data in events if event == "step"}
    passages = hosted.runtime.index.count("utilities")
    assert labels["read"] == "Reading your question" and labels["write"] == "Writing the answer"
    assert labels["search"] == f"Searching Utilities documents ({passages:,} passages)"
    assert labels["check"] == "Checking sources"

    done = events[-1][1]
    timing = done["timing_ms"]
    step_ms = {data["id"]: data["ms"] for event, data in events if event == "step" and data["status"] == "done"}
    assert step_ms["read"] == timing["model_load"] + timing["embed"] and step_ms["search"] == timing["search"]
    assert step_ms["write"] == timing["llm"] and step_ms["check"] == timing["citations"]
    assert done["steps"] == [{"id": data["id"], "label": data["label"], "ms": data["ms"]}
                             for event, data in events if event == "step" and data["status"] == "done"]

    asked = _ask(client).json()
    assert [s["id"] for s in asked["steps"]] == [s["id"] for s in done["steps"]]  # the fallback shows the same steps
    timed = ("timing_ms", "steps")  # the same keys and steps, but measured again
    assert {k: v for k, v in done.items() if k not in timed} == {k: v for k, v in asked.items() if k not in timed}
    assert list(done["timing_ms"]) == list(asked["timing_ms"])
    assert done["refused"] is False and done["uncited"] is False and done["sources"][0]["page"] == 126
    # The index has no printed page numbers yet: the fields are there, empty.
    assert (done["sources"][0]["printed_page"], done["sources"][0]["printed_page_end"]) == (None, None)
    assert done["unverified"] == []  # "5 feet" is the passage's "5 feet"
    assert retriever.divisions == ["utilities", "utilities"]
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ask ")]
    assert len(lines) == 1 and "stream=True" in lines[0] and "uncited=False" in lines[0]
    assert SECRET not in response.text


def test_both_replies_carry_the_printed_page_and_the_prompt_names_it(api):
    """DAR-654: a page that prints "3-14" is PDF page 126; the link keeps the index, the source has both."""
    client, retriever, llm = api
    retriever.printed_page = "3-14"

    asked = _ask(client).json()
    done = _events(_stream(client))[-1][1]

    for source in (asked["sources"][0], done["sources"][0]):
        assert (source["page"], source["printed_page"], source["printed_page_end"]) == (126, "3-14", None)
        assert source["url"].endswith("#page=126")
    assert "[1] (Utilities Accommodation Manual" in llm.messages[1]["content"]
    assert ", p.3-14 (PDF page 126), section 3.6.4.1 Lane and Road Closures)" in llm.messages[1]["content"]


def test_a_streamed_refusal_with_strong_retrieval_double_checks_and_replaces_the_text(api):
    client, retriever, llm = api
    retriever.reranker = object()  # scores are reranker scores, and 2.0 counts as strong retrieval
    llm.reply = [NOT_FOUND, "Within 5 feet [1]."]

    events = _events(_stream(client))

    order = _order(events)
    retry = order.index("retry:start")
    assert order[:retry] == PENDING + ["read:start", "read:done", "search:start", "search:done", "write:start",
                                       "write:done", "check:start", "check:done"]  # no delta: the marker is never shown
    assert events[retry][1]["label"] == "Double-checking the source…"
    assert events[retry + 1] == ("replace", {"text": ""})
    assert set(order[retry + 2:-2]) == {"delta"} and order[-2:] == ["retry:done", "done"]
    done = events[-1][1]
    assert done["retried"] is True and done["refused"] is False and done["answer"] == "Within 5 feet [1]."
    assert (done["first_model"], done["model"]) == ("test/model:free", "test/second:free")


def test_a_streamed_answer_with_a_number_not_in_its_passage_rechecks_and_sends_it_unverified_in_done(api):
    client, _, llm = api
    llm.reply = ["Within 6 feet of the travel lane [1].", "Within 7 feet [1]."]  # the passage says 5 feet

    events = _events(_stream(client))

    order = _order(events)
    recheck = order.index("recheck:start")
    assert events[recheck][1]["label"] == "Checking the numbers against the source…"
    assert events[recheck + 1] == ("replace", {"text": ""})
    assert order[-2:] == ["recheck:done", "done"]
    done = events[-1][1]
    assert done["unverified"] == ["6 ft"] and done["answer"] == "Within 6 feet of the travel lane [1]."
    llm.calls = 0  # the same two replies for the fallback
    assert _ask(client).json()["unverified"] == ["6 ft"]


def test_a_streamed_refusal_refused_again_suggests_another_division(api):
    client, retriever, llm = api
    retriever.reranker = object()
    llm.reply = NOT_FOUND

    events = _events(_stream(client))

    order = _order(events)
    assert "delta" not in order
    assert order[-6:] == ["retry:start", "replace", "retry:done", "suggest:start", "suggest:done", "done"]
    done = events[-1][1]
    assert done["refused"] is True and done["retried"] is True and done["sources"] == []
    # The fake retriever scores every division's passage 2.0, so both other divisions clear the bar.
    assert done["suggest"] == [{"id": "wztc", "name": "Work Zone Traffic Control"},
                               {"id": "tmsd", "name": "Transportation Mobility and Safety"}]
    assert [s["id"] for s in done["steps"]] == ["read", "search", "write", "check", "retry", "suggest"]
    assert [s["id"] for s in _ask(client).json()["steps"]] == ["read", "search", "write", "check", "retry", "suggest"]
    # retry and suggest ran, but only after a refusal, so neither was listed as pending.
    assert [o for o in order if o.endswith(":pending")] == PENDING


def test_a_refusal_after_ask_instead_does_not_suggest_the_divisions_that_refused(api):
    client, retriever, llm = api
    retriever.reranker = object()  # every division's passage scores 2.0, so each would be suggested
    llm.reply = NOT_FOUND
    body = {"question": "When is a lane closure required?", "asker": "wztc", "target": "utilities",
            "refused_by": ["wztc", "no-such-division"]}

    for path in ("/api/ask", "/api/ask/stream"):
        response = client.post(path, json=body)
        done = response.json() if path == "/api/ask" else _events(response)[-1][1]
        assert done["refused"] is True
        assert [s["id"] for s in done["suggest"]] == ["tmsd"]  # Work Zone refused already; the unknown id is ignored


def test_the_stream_lists_the_expected_steps_as_pending_before_the_first_starts(api, monkeypatch):
    client, retriever, _ = api

    events = _events(_stream(client))

    pending = [(data["id"], data["label"], data["ms"]) for event, data in events[:4]]
    assert _order(events[:4]) == PENDING and {ms for _, _, ms in pending} == {0}
    labels = {data["id"]: data["label"] for event, data in events if event == "step" and data["status"] != "pending"}
    assert all(labels[step] == label for step, label, _ in pending)  # the same labels as when they run
    assert _order(events[4:5]) == ["read:start"]

    # With a reranker the rerank step is listed between search and write. The fake search
    # finds one passage, which the retriever never reranks: listed, never started, not in steps.
    monkeypatch.setattr(hosted.runtime, "settings", dataclasses.replace(hosted.runtime.settings, rerank=True))
    retriever.reranker = object()
    events = _events(_stream(client))
    order = _order(events)
    assert order[:6] == ["read:pending", "search:pending", "rerank:pending", "write:pending", "check:pending",
                         "read:start"]
    assert "rerank:start" not in order
    assert [s["id"] for s in events[-1][1]["steps"]] == ["read", "search", "write", "check"]


def test_ask_without_a_stream_reports_only_the_finished_steps(api):
    client, _, _ = api
    steps = _ask(client).json()["steps"]
    assert [s["id"] for s in steps] == ["read", "search", "write", "check"]
    assert all(set(s) == {"id", "label", "ms"} for s in steps)


def test_an_uncited_answer_is_kept_and_flagged_by_both_endpoints(api):
    client, _, llm = api
    # No number either, so neither asking again (the same reply) nor the number match can cite it.
    llm.reply = "Close the lane next to the work."

    streamed = _events(_stream(client))[-1]
    asked = _ask(client).json()

    assert streamed[0] == "done"
    for data in (streamed[1], asked):
        assert data["uncited"] is True and data["refused"] is False and data["sources"] == []
        assert data["answer"] == "Close the lane next to the work." and data["citation_fix"] is None


def test_half_of_a_character_split_across_two_events_does_not_break_the_stream(api):
    client, _, llm = api
    llm.reply = "Within 5 feet \ud83d [1]."  # the first half of an emoji's surrogate pair

    events = _events(_stream(client))

    assert events[-1][0] == "done" and events[-1][1]["answer"] == "Within 5 feet \ud83d [1]."


def test_a_model_error_ends_the_stream_with_a_friendly_error_event(api):
    client, _, llm = api
    llm.reply = LLMError(BUSY, status=429, detail="upstream said no")

    response = _stream(client)

    events = _events(response)
    assert events[-1] == ("error", {"error": BUSY, "status": 429})
    assert "done" not in _order(events) and "upstream said no" not in response.text


def test_a_streamed_answer_that_outlasts_the_time_budget_ends_with_an_error(api, monkeypatch):
    client, _, llm = api

    class _Never:
        model, text = "test/model:free", ""

        def __aiter__(self):
            return self._pieces()

        async def _pieces(self):
            await asyncio.sleep(30)
            yield "never"

    llm.complete_stream = lambda messages, models=None: _Never()
    monkeypatch.setattr(hosted, "MIN_ANSWER_SECONDS", 0.05)
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, request_budget_seconds=0.0))

    assert _events(_stream(client))[-1] == ("error", {"error": TOO_SLOW, "status": 504})


def test_a_stream_still_ends_before_vercel_stops_the_function(api, monkeypatch):
    client, _, _ = api

    def slow_models(llm, judge=None):
        time.sleep(0.5)  # a cold start that eats the budget before the answer's own deadline starts
        raise AssertionError("never reached: the stream stops first")

    monkeypatch.setattr(hosted.runtime, "answerer", slow_models)
    # The stream stops STREAM_MARGIN_SECONDS after the request budget: here 0.2 s after a budget of 0.
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, request_budget_seconds=0.0))
    monkeypatch.setattr(hosted, "STREAM_MARGIN_SECONDS", 0.2)

    events = _events(_stream(client))

    assert _order(events) == PENDING + ["read:start", "error"]
    assert events[-1][1] == {"error": TOO_SLOW, "status": 504}


def test_stream_requests_get_the_same_checks_as_ask(api, monkeypatch):
    client, retriever, _ = api

    blank = _stream(client, question="  ")
    assert blank.status_code == 400 and blank.json() == {"error": "Please type a question."}
    monkeypatch.setattr(hosted, "limiter", hosted._RateLimiter(1))
    assert _stream(client).status_code == 200
    limited = _stream(client)
    assert limited.status_code == 429 and "error" in limited.json()
    assert retriever.divisions == ["utilities"]


def test_stream_events_reach_the_client_before_the_model_has_finished(api):
    # TestClient hands over a streamed response only once it is complete, so the event
    # generator is read directly: the steps and the first words must come out while the
    # model is still held back, not all at once when it finishes.
    _, _, llm = api
    gate = asyncio.Event()

    class _Held:
        model, text = "test/model:free", ""

        def __aiter__(self):
            return self._pieces()

        async def _pieces(self):
            yield "Within 5 feet of the travel lane "
            await gate.wait()
            yield "on an undivided facility [1]."
            self.text = "Within 5 feet of the travel lane on an undivided facility [1]."

    llm.complete_stream = lambda messages, models=None: _Held()
    question = hosted.Question("When is a lane closure required?", hosted.BY_ID["wztc"], hosted.BY_ID["utilities"], None, [])

    async def run():
        seen = []

        async def read():
            async for chunk in hosted._events(question, time.monotonic()):
                seen.append(chunk)

        reader = asyncio.create_task(read())
        for _ in range(500):
            if any(c.startswith("event: delta") for c in seen):
                break
            await asyncio.sleep(0.01)
        before = list(seen)
        gate.set()
        await asyncio.wait_for(reader, 10)
        return before, seen

    before, seen = asyncio.run(run())
    assert any(c.startswith("event: step") for c in before)
    assert any(c.startswith("event: delta") for c in before)
    assert not any(c.startswith("event: done") for c in before)
    assert seen[-1].startswith("event: done")


def test_openai_provider_answers_and_health_names_it_without_the_key(api, monkeypatch):
    # DAR-679: with LLM_PROVIDER=openai and its key, no OpenRouter key is needed, and health lists OpenAI's model first.
    client, _, _ = api
    openai = dataclasses.replace(hosted.settings, llm_provider="openai", openai_api_key="sk-openai-secret",
                                 openrouter_api_key=None)
    monkeypatch.setattr(hosted, "settings", openai)
    assert _ask(client).status_code == 200
    health = client.get("/api/health").json()
    assert health["llm_provider"] == "openai" and health["llm_configured"] is True
    assert health["llm_models"] == [openai.openai_model]
    assert "sk-openai-secret" not in str(health)

    # The key removed: OpenRouter answers when it has a key, and with neither the question is refused up front.
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(openai, openai_api_key=None, openrouter_api_key=SECRET))
    health = client.get("/api/health").json()
    assert health["llm_provider"] == "openrouter" and all(m.endswith(":free") for m in health["llm_models"])
    assert _ask(client).status_code == 200
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(openai, openai_api_key=None))
    assert _ask(client).status_code == 503


def test_a_free_answer_in_place_of_openai_is_flagged_in_ask_and_in_the_streams_done(api, monkeypatch):
    # DAR-735: OpenAI fails, the free model answers, and the reply says so for the page's notice.
    client, _, _ = api
    free = "nvidia/nemotron-3-ultra-550b-a55b:free"
    text = "Within 5 feet of the travel lane [1]."

    def handler(request):
        if str(request.url) == OPENAI_URL:
            return httpx.Response(500, text="oops")
        if json.loads(request.content).get("stream"):
            event = {"model": free, "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": "stop"}]}
            return httpx.Response(200, text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json={"model": free, "choices": [{"finish_reason": "stop", "message": {"content": text}}]})

    settings = load_settings({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-openai", "OPENROUTER_API_KEY": SECRET})
    monkeypatch.setattr(hosted, "_make_llm", lambda: client_from_settings(settings, transport=httpx.MockTransport(handler)))

    asked = _ask(client).json()
    done = _events(_stream(client))[-1]
    assert done[0] == "done"
    for reply in (asked, done[1]):
        assert reply["model"] == free and reply["refused"] is False and reply["backup_model"] is True


def test_the_free_models_answering_as_configured_carry_no_backup_flag(api):
    client, _, _ = api
    assert _ask(client).json()["backup_model"] is False
    assert _events(_stream(client))[-1][1]["backup_model"] is False


# "All divisions" (DAR-666)

def test_all_divisions_searches_every_division_once_and_labels_each_source(api):
    client, retriever, llm = api
    llm.reply = "Utility work next to a travel lane needs a lane closure [1], and the closure needs a taper [2]."

    data = _ask(client, target="all").json()

    assert retriever.divisions == ["*all*"] and retriever.across == ["wztc", "utilities", "tmsd"]
    assert data["target"] == {"id": "all", "name": "All divisions"}
    assert [s["division"] for s in data["sources"]] == ["utilities", "wztc"]
    assert all(s["level_label"] for s in data["sources"])  # and its level (DAR-674)
    system, user = llm.messages[0]["content"], llm.messages[1]["content"]
    assert "every division in this demo" in system and "8. Each passage's heading starts with the division" in system
    assert user.startswith("Passages from every division's documents:")
    assert "[1] (Utilities · Utilities Accommodation Manual" in user
    assert "[2] (Work Zone Traffic Control · " in user


def test_all_divisions_refusal_suggests_no_division_and_names_every_one(api):
    client, retriever, llm = api
    llm.reply = NOT_FOUND

    data = _ask(client, "What is the hourly rate for law enforcement?", target="all").json()

    assert data["refused"] is True and data["sources"] == [] and data["suggest"] == []
    assert data["answer"].startswith("I couldn't find an answer to that in any division's documents")
    # The refusal's search for a division to suggest never ran: every division was searched already.
    assert retriever.divisions == ["*all*"]


def test_all_divisions_searches_the_ticked_documents_of_any_division(api, small_index):
    client, retriever, _ = api

    ticked = client.post("/api/ask", json={"question": "When is a lane closure required?", "asker": "wztc",
                                           "target": "all", "documents": [UAM, TMP, "not-a-document.pdf"]}).json()
    everything = _ask(client, target="all").json()

    assert retriever.sources == [[UAM, TMP], None]
    assert ticked["searched"] == {"documents": 2, "passages": 5}
    assert everything["searched"] == {"documents": len(ALL.documents), "passages": 5}


def test_all_divisions_is_a_target_only(api):
    client, _, _ = api
    assert _ask(client, asker="all", target="utilities").status_code == 400


def test_the_stream_says_it_searches_every_division(api):
    client, _, _ = api
    events = _events(_stream(client, target="all"))
    labels = {data["id"]: data.get("label") for event, data in events if event == "step"}
    assert labels["search"].startswith("Searching every division's documents (")
    assert events[-1][0] == "done" and events[-1][1]["target"]["id"] == "all"


def test_all_divisions_never_serves_a_checked_answer(api, monkeypatch):
    client, _, _ = api
    monkeypatch.setattr(hosted, "settings", dataclasses.replace(hosted.settings, faq=True))

    async def lookup(*args, **kwargs):
        raise AssertionError("an All divisions question must not look up a stored answer")

    monkeypatch.setattr(hosted.faq, "lookup", lookup)
    assert _ask(client, target="all").json()["checked_answer"] is None
