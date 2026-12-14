"""DAR-746: does reranking fewer candidates lose expected pages? Dev sets only, no model calls.

    python -m evaluation.speed.candidates_check evaluation/speed/results/<name>.json

Runs eval/retrieval_pages.json + table_questions (with pages) + image_table + twin cases through the hosted
Retriever exactly as /api/ask ranks them (retrieve, k=top_k), at several RERANK_CANDIDATES, and the same
questions with target "all" through retrieve_across at several ALL_DIVISIONS_CANDIDATES.
A case hits when a top-5 hit is on an expected page (and of the expected document when the case names one).
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hosted"))
from divrag.config import load_settings  # noqa: E402
from divrag.divisions import DIVISIONS  # noqa: E402
from divrag.embedder import Embedder, model_cache_dir, reranker_from_settings  # noqa: E402
from divrag.index_file import IndexFile  # noqa: E402
from divrag.retrieval import Retriever  # noqa: E402
from divrag.timing import StepTimer  # noqa: E402

E = ROOT / "eval"


def cases():
    out = []
    for c in [c for c in json.loads((E / "retrieval_pages.json").read_text(encoding="utf-8"))["cases"] if c.get("pages")]:
        out.append(dict(id=c["id"], division=c["division"], question=c["question"], pages=c["pages"], source=None))
    for c in json.loads((E / "table_questions.json").read_text(encoding="utf-8"))["cases"]:
        if c.get("pages"):
            out.append(dict(id=c["id"], division="wztc", question=c["question"], pages=[int(p) for p in c["pages"]],
                            source=None))
    for f in ("image_table_questions.json", "twin_table_questions.json"):
        for c in json.loads((E / f).read_text(encoding="utf-8"))["cases"]:
            out.append(dict(id=c["id"], division=c["division"], question=c["question"], pages=c["pages"],
                            source=c.get("source")))
    return out


def rank(hits, case):
    for i, h in enumerate(hits[:5], 1):
        c = h.chunk
        if case["source"] and c.get("source") != case["source"]:
            continue
        lo, hi = c.get("page"), c.get("page_end") or c.get("page")
        if lo and any(lo <= p <= hi for p in case["pages"]):
            return i
    return None


def main():
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)  # hosted/ never loads .env itself
    s = load_settings()
    index = IndexFile.load(s.index_dir)
    cache = model_cache_dir()
    retriever = Retriever(index, Embedder(index.model, cache_dir=cache), reranker_from_settings(s, cache_dir=cache),
                          **s.retriever_options())
    retriever.warm_up()
    divisions = [d.id for d in DIVISIONS]
    cs = cases()
    print(f"{len(cs)} cases, top_k {s.top_k}")
    results = {}
    for mode, values in (("division", (40, 30, 20)), ("all", (40, 30, 20))):
        for n in values:
            rows = []
            for c in cs:
                t = StepTimer()
                if mode == "division":
                    hits = retriever.retrieve(c["question"], division=c["division"], k=s.top_k, timer=t, candidates=n)
                else:
                    hits = retriever.retrieve_across(c["question"], divisions, k=s.top_k, timer=t, merged=n)
                rows.append(dict(id=c["id"], rank=rank(hits, c), rerank_ms=t.as_ms().get("rerank", 0)))
            results[f"{mode}-{n}"] = rows
            hit = sum(r["rank"] is not None for r in rows)
            print(f"{mode:8} {n:3}: hit@5 {hit}/{len(rows)}  hit@1 {sum(r['rank'] == 1 for r in rows)}  "
                  f"rerank median {statistics.median(r['rerank_ms'] for r in rows)} ms", flush=True)
    for mode in ("division", "all"):
        base = {r["id"]: r["rank"] for r in results[f"{mode}-40"]}
        for n in (30, 20):
            for r in results[f"{mode}-{n}"]:
                if (base[r["id"]] is None) != (r["rank"] is None):
                    print(f"  {mode} {n}: {r['id']} rank {base[r['id']]} -> {r['rank']}")
    Path(sys.argv[1]).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
