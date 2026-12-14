"""Time live answers on deployed copies of the site, side by side (DAR-746).

    python -m evaluation.speed.run --out evaluation/speed/results/<label>.json --round r1 \\
        --site threads1=https://<preview-a>.vercel.app --site default=https://<preview-b>.vercel.app

Asks each question of every site in turn (so the sites see the same minutes of
Vercel load) and records the client's wall time with the server's timing_ms
(model_load, rerank, llm, compare...). Results are appended to --out, so rounds
add up in one file; `--summary` prints medians per site from it.

The questions are development items only (the tuning split of the locked set,
plus the two production cases DAR-746 quotes: a follow-up after an unrelated
turn, and a two-part All divisions question with each part also asked alone).
Never point this at held-out items without a cost estimate on the ticket.

Previews sit behind Vercel login: VERCEL_BYPASS is sent as
x-vercel-protection-bypass. `--cold` first asks one question of each site with
no /api/warm, to time a first request on a fresh instance.
"""

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

import httpx

UNRELATED_TURN = {"question": "Who pays for a detour?",
                  "answer": "The Utilities Accommodation Manual says the utility owner pays for a detour it needs [1]."}

# (id, target division, question, history)
QUESTIONS = [
    ("wztc-005", "wztc", "In NCDOT's guidelines for determining work zone level of significance, what project length "
                         "puts a rural widening project in a significant category?", []),
    ("wztc-009", "wztc", "What size does the MUTCD list for the End Work Zone Speed Limit (R2-12) sign on a freeway "
                         "or expressway?", []),
    ("wztc-016", "wztc", "What minimum size does MUTCD Table 6G-1 list for a Yield (R1-2) sign?", []),
    ("wztc-037", "wztc", "According to NCDOT's maintenance traffic control guidelines, what share of a traffic cone's "
                         "weight must be in its base?", []),
    ("utilities-001", "utilities", "Using Table 3-1 of the Utilities Accommodation Manual, what minimum cover is "
                                   "required for a transverse HDD installation?", []),
    ("utilities-018", "utilities", "Where a guardrail is present, how far behind the face of the guardrail must a "
                                   "street light pole be placed?", []),
    ("utilities-026", "utilities", "When a utility abandons a pipe in place in NCDOT right of way, how full does it "
                                   "have to be grouted?", []),
    ("tmsd-003", "tmsd", "In Detail 3-2A, what runout length LR applies at 60 mph with an ADT of 800 to 2,000?", []),
    ("tmsd-034", "tmsd", "Which TOD form is filled out when a TODS attraction changes ownership?", []),
    ("tmsd-043", "tmsd", "Which NCDOT district office covers Onslow and Pender counties?", []),
    ("followup-6B-2", "wztc", "The MUTCD says Table 6B-2 may be used to set the length of a longitudinal buffer "
                              "space. What length does it give for 50 mph?", [UNRELATED_TURN]),
    ("all-2part", "all", "What minimum size does the MUTCD list for a Yield (R1-2) sign? Also, in Detail 3-2A, what "
                         "runout length LR applies at 60 mph with an ADT of 800 to 2,000?", []),
    ("all-part1", "all", "What minimum size does the MUTCD list for a Yield (R1-2) sign?", []),
    ("all-part2", "all", "In Detail 3-2A, what runout length LR applies at 60 mph with an ADT of 800 to 2,000?", []),
]

PAUSE_SECONDS = 8  # the site's limiter: RATE_LIMIT_PER_MINUTE (8) per client IP per instance


def ask(client: httpx.Client, site: str, item) -> Dict:
    qid, target, question, history = item
    body = {"question": question, "asker": "utilities" if target == "wztc" else "wztc", "target": target,
            "history": history, "documents": None}
    for _ in range(4):
        started = time.perf_counter()
        reply = client.post(f"{site}/api/ask", json=body)
        wall = round((time.perf_counter() - started) * 1000)
        if reply.status_code == 429:
            time.sleep(20)
            continue
        data = reply.json() if reply.headers.get("content-type", "").startswith("application/json") else {}
        return {"id": qid, "status": reply.status_code, "wall_ms": wall, "timing_ms": data.get("timing_ms"),
                "refused": data.get("refused"), "error": data.get("error")}
    return {"id": qid, "status": 429, "wall_ms": None, "timing_ms": None}


def run(sites: Dict[str, str], out: Path, label: str, cold: bool) -> None:
    secret = os.environ.get("VERCEL_BYPASS", "")
    headers = {"x-vercel-protection-bypass": secret} if secret else {}
    results: List[Dict] = json.loads(out.read_text()) if out.exists() else []
    with httpx.Client(headers=headers, timeout=90, follow_redirects=True) as client:
        for name, site in sites.items():
            health = client.get(f"{site}/api/health").json()
            print(f"{name}: cpus {health.get('cpus')}, {health.get('llm_provider')}", flush=True)
            results.append({"site": name, "round": label, "health_cpus": health.get("cpus")})
        items = ([("cold",) + QUESTIONS[2][1:]] if cold else []) + QUESTIONS
        for item in items:
            for name, site in sites.items():
                record = ask(client, site, item)
                record.update(site=name, round=label)
                results.append(record)
                t = record["timing_ms"] or {}
                print(f"{label} {name:10} {item[0]:14} {record['status']} wall={record['wall_ms']} "
                      f"total={t.get('total')} rerank={t.get('rerank')} load={t.get('model_load')} "
                      f"llm={t.get('llm')}", flush=True)
            time.sleep(PAUSE_SECONDS)
            out.write_text(json.dumps(results, indent=1))
    out.write_text(json.dumps(results, indent=1))


def summary(out: Path, skip_cold: bool = True) -> None:
    """Median total and rerank per site over warm answers, and the per-question medians."""
    saved = json.loads(out.read_text())
    saved = saved["results"] if isinstance(saved, dict) else saved  # a saved report wraps them with its sites
    rows = [r for r in saved if r.get("timing_ms") and r.get("status") == 200]
    warm = [r for r in rows if not (skip_cold and (r["id"] == "cold" or (r["timing_ms"].get("model_load") or 0) > 100))]
    for site in sorted({r["site"] for r in warm}):
        mine = [r for r in warm if r["site"] == site]
        med = lambda key: statistics.median(r["timing_ms"].get(key) or 0 for r in mine)  # noqa: E731
        print(f"{site:10} n={len(mine):3}  total median {med('total') / 1000:.1f} s  rerank median "
              f"{med('rerank') / 1000:.2f} s  llm median {med('llm') / 1000:.1f} s")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.speed.run", description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--round", default="r1")
    parser.add_argument("--site", action="append", default=[], help="name=https://... (repeat)")
    parser.add_argument("--cold", action="store_true", help="first ask one question with no warm-up")
    parser.add_argument("--summary", action="store_true", help="only print medians from --out")
    args = parser.parse_args(argv)
    if args.summary:
        summary(args.out)
        return 0
    sites = dict(s.split("=", 1) for s in args.site)
    if not sites:
        parser.error("give at least one --site name=url")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    run({k: v.rstrip("/") for k, v in sites.items()}, args.out, args.round, args.cold)
    return 0


if __name__ == "__main__":
    sys.exit(main())
