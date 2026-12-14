"""Tests for the answer check (DAR-748): every final answer is judged against its cited passages and flagged when unsure."""

import asyncio
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hosted"))

from divrag import judge as judge_module  # noqa: E402
from divrag.answer import Answerer, LiveSteps, live_step_labels  # noqa: E402
from divrag.config import load_settings  # noqa: E402
from divrag.divisions import BY_ID  # noqa: E402
from divrag.index_file import Hit  # noqa: E402
from divrag.judge import FLAG_NOTICE, NOT_CHECKED_NOTICE, Judge, judge_from_settings, parse  # noqa: E402
from divrag.llm import Completion, LLMError, OpenAIClient  # noqa: E402
from divrag.spend import MONTHLY_LIMIT, SpendLedger  # noqa: E402
from divrag.timing import STEPS, StepTimer  # noqa: E402

TMP = "TMP Design Manual (Combined, No Links).pdf"
QUESTION = "What is the taper length for a lane closure at 45 mph?"
ANSWER = "The merging taper at 45 mph is 540 ft [2]."


def _hits():
    return [
        Hit(1.0, {"text": "Shoulder tapers are one third of L.", "source": TMP, "page": 30, "section": None, "division": "wztc"}),
        Hit(0.9, {"text": "Merging taper L = WS for 45 mph and over: 12 ft lane, 45 mph, L = 540 ft.", "source": TMP,
                  "page": 31, "section": None, "division": "wztc"}),
        Hit(0.8, {"text": "Buffer space lengths by speed.", "source": TMP, "page": 32, "section": None, "division": "wztc"}),
    ]


def _verdict(verdict="supported", confidence=0.92, reason="The 540 ft is in passage 2.", claims=()):
    return json.dumps({"verdict": verdict, "confidence": confidence, "reason": reason,
                       "unsupported_claims": list(claims)})


class _LLM:
    """The answering model: replies in order."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def retry_models(self, used):
        return [used]

    async def complete(self, messages, models=None):
        self.calls.append(messages)
        return Completion(self.replies[min(len(self.calls), len(self.replies)) - 1], "test/model")


class _JudgeClient:
    def __init__(self, reply=None, error=None, delay=0.0):
        self.reply, self.error, self.delay = reply, error, delay
        self.calls = []

    async def complete(self, messages, models=None):
        self.calls.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return Completion(self.reply, "gpt-judge")


class _Retriever:
    reranker = None


def _ask(judge, replies=(ANSWER,), hits=None, timer=None, deadline=None):
    llm = _LLM(replies)
    answerer = Answerer(_Retriever(), llm, retry_min_score=None, judge=judge)
    result = asyncio.run(answerer.answer(QUESTION, BY_ID["wztc"], BY_ID["wztc"], hits or _hits(), deadline=deadline,
                                         timer=timer))
    return result, llm


def test_the_judge_reads_the_answer_with_only_the_passages_it_cites():
    client = _JudgeClient(_verdict())
    timer = StepTimer()
    result, llm = _ask(Judge(client), timer=timer)
    assert len(llm.calls) == 1 and len(client.calls) == 1
    prompt = client.calls[0][-1]["content"]
    assert ANSWER in prompt and QUESTION in prompt
    # Passage 2 only, under its own number and heading, so the judge's prompt stays small.
    assert "[2] (Work Zone Traffic Control Design Manual" in prompt and "L = 540 ft" in prompt
    assert "Shoulder tapers" not in prompt and "Buffer space" not in prompt
    check = result.as_dict()["check"]
    assert check["checked"] and check["verdict"] == "supported" and not check["flagged"]
    assert check["notice"] is None and check["model"] == "gpt-judge"
    # The answer and its citations are as they were.
    assert result.answer == "The merging taper at 45 mph is 540 ft [1]." and len(result.sources) == 1
    assert "judge" in STEPS and "judge" in timer.as_ms()


def test_anything_but_a_confident_supported_is_flagged_and_the_answer_is_kept():
    for verdict, confidence in (("partially_supported", 0.9), ("not_supported", 0.95), ("supported", 0.5)):
        client = _JudgeClient(_verdict(verdict, confidence, "The 45 mph speed is not in the passage."))
        result, _ = _ask(Judge(client, min_confidence=0.7))
        check = result.as_dict()["check"]
        assert check["flagged"] and check["notice"] == FLAG_NOTICE, (verdict, confidence)
        assert not result.refused and result.sources and "540 ft" in result.answer
    # At the threshold, a supported answer is not flagged.
    result, _ = _ask(Judge(_JudgeClient(_verdict("supported", 0.7)), min_confidence=0.7))
    assert not result.check.flagged


def test_the_unverified_numbers_go_to_the_judge_as_hints():
    client = _JudgeClient(_verdict("not_supported", 0.9))
    result, _ = _ask(Judge(client), replies=["The merging taper at 45 mph is 600 ft [2]."] * 2)
    assert result.unverified == ["600 ft"]
    assert "did not find these numbers in the cited passages" in client.calls[0][-1]["content"]
    assert "600 ft" in client.calls[0][-1]["content"]


def test_a_check_that_cannot_run_marks_the_answer_not_checked():
    cases = [
        (Judge(None), "no_key"),
        (Judge(_JudgeClient(error=LLMError(MONTHLY_LIMIT))), "budget"),
        (Judge(_JudgeClient(error=LLMError("The AI service didn't respond."))), "error"),
        (Judge(_JudgeClient(reply="I think it is fine.")), "unreadable"),
        (Judge(_JudgeClient(_verdict(), delay=0.5), max_seconds=0.05), "timeout"),
    ]
    for judge, why in cases:
        result, _ = _ask(judge)
        check = result.as_dict()["check"]
        assert not check["checked"] and check["skipped"] == why, why
        assert not check["flagged"] and check["notice"] == NOT_CHECKED_NOTICE
        assert "540 ft" in result.answer and result.sources


def test_too_little_time_left_skips_the_check():
    import time

    client = _JudgeClient(_verdict())
    result, _ = _ask(Judge(client), deadline=time.monotonic() + 1.0)
    assert result.check.skipped == "no_time" and not client.calls


def test_no_check_when_the_setting_is_off_or_for_a_refusal():
    result, _ = _ask(None)
    assert result.check is None and result.as_dict()["check"] is None
    client = _JudgeClient(_verdict())
    result, _ = _ask(Judge(client), replies=["NOT_IN_DOCUMENTS"])
    assert result.refused and result.check is None and not client.calls


def test_parse_reads_the_judges_json_and_rejects_anything_else():
    v = parse('Sure: {"verdict": "Partially Supported", "confidence": 85, "reason": "x", "unsupported_claims": ["a", ""]}')
    assert v.verdict == "partially_supported" and v.confidence == 0.85 and v.unsupported_claims == ["a"]
    assert parse('{"verdict": "maybe", "confidence": 0.9}') is None
    assert parse('{"verdict": "supported"}') is None
    assert parse("no json here") is None


def test_the_streamed_answer_shows_a_checking_step():
    events = []
    timer = StepTimer(LiveSteps(live_step_labels(BY_ID["wztc"], 100, 5), emit=lambda e, d: events.append((e, d))))
    llm = _LLM([ANSWER])
    llm.complete_stream = lambda messages, models=None: _Stream(ANSWER)
    answerer = Answerer(_Retriever(), llm, retry_min_score=None, judge=Judge(_JudgeClient(_verdict())))
    result = asyncio.run(answerer.answer_stream(QUESTION, BY_ID["wztc"], BY_ID["wztc"], _hits(),
                                                lambda e, d: events.append((e, d)), timer=timer))
    assert result.check.verdict == "supported"
    judged = [d for e, d in events if e == "step" and d["id"] == "judge"]
    assert [d["status"] for d in judged] == ["start", "done"]
    assert judged[0]["label"] == "Checking the answer against the cited pages…"


class _Stream:
    def __init__(self, text):
        self.text, self.model = text, "test/model"

    def __aiter__(self):
        async def gen():
            yield self.text
        return gen()


def test_settings_and_the_judge_client_use_openai_only_on_the_spend_ledger():
    base = {"OPENROUTER_API_KEY": "or-key"}
    assert not load_settings(base).answer_judge
    assert judge_from_settings(load_settings(base)) is None
    on = load_settings({**base, "ANSWER_JUDGE": "on", "ANSWER_JUDGE_MIN_CONFIDENCE": "0.8"})
    assert on.answer_judge and on.answer_judge_min_confidence == 0.8 and on.answer_judge_model == "gpt-6.1-terra"
    # On without an OpenAI key: a judge that marks every answer not checked, never a free model.
    assert judge_from_settings(on).client is None
    keyed = load_settings({**base, "ANSWER_JUDGE": "1", "OPENAI_API_KEY": "sk-test"})
    ledger = SpendLedger()
    judge = judge_from_settings(keyed, ledger=ledger)
    assert isinstance(judge.client, OpenAIClient) and judge.client.ledger is ledger
    assert judge_from_settings(keyed).client is not judge.client  # one client per request: its token count is its own
    assert judge.client.models == ["gpt-6.1-terra"] and judge.client.prices == (1.0, 5.0)
    for bad in ({"ANSWER_JUDGE": "maybe"}, {"ANSWER_JUDGE_MIN_CONFIDENCE": "1.5"},
                {"ANSWER_JUDGE": "on", "ANSWER_JUDGE_MODEL": "gpt-unknown"}):
        try:
            load_settings({**base, **bad})
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")
    cheap = load_settings({**base, "ANSWER_JUDGE": "on", "ANSWER_JUDGE_MODEL": "gpt-unknown",
                           "ANSWER_JUDGE_PRICE_PER_MILLION": "0.1,0.4"})
    assert cheap.answer_judge_prices == (0.1, 0.4)


def test_the_judges_calls_are_charged_and_stop_at_the_monthly_limit():
    reply = {"choices": [{"message": {"content": _verdict()}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 2000, "completion_tokens": 100}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=reply))
    ledger = SpendLedger(budget_usd=1.0, margin_usd=0.5)
    keyed = load_settings({"ANSWER_JUDGE": "on", "OPENAI_API_KEY": "sk-test"})
    judge = judge_from_settings(keyed, ledger=ledger, transport=transport)
    verdict = asyncio.run(judge.check(QUESTION, ANSWER, "[2] passage"))
    assert verdict.checked and verdict.verdict == "supported"
    assert verdict.tokens == [2000, 100]
    assert abs(asyncio.run(ledger.total_usd()) - 0.0025) < 1e-6  # 2,000 in at $1/M + 100 out at $5/M
    over = SpendLedger(budget_usd=1.0, margin_usd=0.5)
    asyncio.run(over.charge("gpt-6.1-terra", (1.0, 5.0), (600_000, 0)))
    judge = judge_from_settings(keyed, ledger=over, transport=transport)
    verdict = asyncio.run(judge.check(QUESTION, ANSWER, "[2] passage"))
    assert not verdict.checked and verdict.skipped == "budget"


def test_module_constants_follow_the_ticket():
    assert judge_module.DEFAULT_MIN_CONFIDENCE == 0.7
    assert judge_module.JUDGE_MAX_SECONDS <= 8.0
