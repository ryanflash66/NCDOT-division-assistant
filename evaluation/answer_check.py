"""Compare a run with the answer check off and one with it on (DAR-748): accuracy, catch rate, false alarms, time, cost.

    py -m evaluation.answer_check --off docs/heldout-set/OFF.json --on docs/heldout-set/ON.json \
        --cache evaluation/heldout/results/cache.jsonl --out docs/answer-check/heldout.md

Both reports are runs of evaluation.locked.run / evaluation.heldout.run. The
on run's verdicts are read from its cached payloads (the reports keep only the
scored fields). Definitions, on the scorer's own columns (evaluation/locked/score.py):

- wrong answer: `critical`, a confident wrong answer (a cited answer with the
  wrong value, or an answer to a question the documents don't cover);
- right answer: `value_ok` (or `clarify_ok`) and not refused;
- catch rate: wrong answers the judge flagged;
- false alarm rate: right answers the judge flagged;
- wrong answers shown without any warning: `critical` and no flag at all (the
  judge's, the unverified-number flag, "No source cited").

The check never changes an answer, so the off and on runs differ in their
answers only by the run-to-run variation of the model.
"""

import argparse
import json
import sys
import math
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# gpt-6.1-terra, dollars per million tokens in and out (hosted/divrag/spend.py PRICES_PER_MILLION).
DEFAULT_PRICES = (1.0, 5.0)


def _load(path: str) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _records(cache: str, answer_config: str) -> Dict[str, Dict[str, Any]]:
    """The latest cached answer record per item for one answer_config."""
    out: Dict[str, Dict[str, Any]] = {}
    for line in Path(cache).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("kind") == "answer" and record.get("answer_config") == answer_config:
            out[record["id"]] = record
    return out


def _right(row: Dict[str, Any]) -> bool:
    return not row.get("refused") and bool(row.get("value_ok") or row.get("clarify_ok"))


def _warned(row: Dict[str, Any], check: Optional[Dict[str, Any]] = None) -> bool:
    """Any warning the reader sees on this answer."""
    return bool(row.get("flagged") or row.get("uncited") or (check or {}).get("flagged"))


def _pct(k: int, n: int) -> str:
    return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "-"


def _quantile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _seconds(ms: Optional[float]) -> str:
    return "-" if ms is None else f"{ms / 1000:.1f} s"


def compare(off: Dict[str, Any], on: Dict[str, Any], records: Dict[str, Dict[str, Any]],
            prices: Tuple[float, float] = DEFAULT_PRICES) -> Dict[str, Any]:
    off_rows = {r["id"]: r for r in off["items"]}
    on_rows = {r["id"]: r for r in on["items"]}
    ids = [i for i in on_rows if i in off_rows and on_rows[i].get("refused") is not None
           and off_rows[i].get("refused") is not None]
    checks = {i: ((records.get(i) or {}).get("answer") or {}).get("check") for i in ids}
    timings = {i: (records.get(i) or {}).get("timing_ms") or {} for i in ids}

    def side(rows: Dict[str, Dict[str, Any]], judged: bool) -> Dict[str, Any]:
        answer_items = [i for i in ids if rows[i].get("value_ok") is not None]
        critical = [i for i in ids if rows[i].get("critical")]
        silent = [i for i in critical if not _warned(rows[i], checks[i] if judged else None)]
        totals = [rows[i]["seconds"] * 1000 for i in ids if rows[i].get("seconds") is not None]
        return {
            "value_ok": (sum(1 for i in answer_items if rows[i]["value_ok"]), len(answer_items)),
            "critical": (len(critical), len(ids)),
            "silent_wrong": (len(silent), len(ids)),
            "total_p50": _quantile(totals, 0.5), "total_p95": _quantile(totals, 0.95),
        }

    answered = [i for i in ids if not on_rows[i].get("refused")]
    checked = [i for i in answered if (checks[i] or {}).get("checked")]
    flagged = [i for i in checked if checks[i].get("flagged")]
    wrong = [i for i in answered if on_rows[i].get("critical")]
    right = [i for i in answered if _right(on_rows[i])]
    skipped: Dict[str, int] = {}
    for i in answered:
        if not (checks[i] or {}).get("checked"):
            why = (checks[i] or {}).get("skipped") or "no check in payload"
            skipped[why] = skipped.get(why, 0) + 1
    judge_ms = [timings[i].get("judge") for i in checked if timings[i].get("judge")]
    tokens = [checks[i]["tokens"] for i in checked if checks[i].get("tokens")]
    cost = [(t[0] * prices[0] + t[1] * prices[1]) / 1e6 for t in tokens]
    verdicts: Dict[str, int] = {}
    for i in checked:
        verdicts[checks[i]["verdict"]] = verdicts.get(checks[i]["verdict"], 0) + 1
    return {
        "items": len(ids),
        "off": side(off_rows, False),
        "on": side(on_rows, True),
        "answered": len(answered),
        "checked": len(checked),
        "skipped": skipped,
        "verdicts": verdicts,
        "flagged": len(flagged),
        "catch": (sum(1 for i in wrong if i in flagged), len(wrong)),
        "false_alarm": (sum(1 for i in right if i in flagged), len(right)),
        "caught_ids": [i for i in wrong if i in flagged],
        "missed_ids": [i for i in wrong if i not in flagged],
        "false_alarm_ids": [i for i in right if i in flagged],
        "judge_p50": _quantile(judge_ms, 0.5), "judge_p95": _quantile(judge_ms, 0.95),
        "judge_mean": statistics.mean(judge_ms) if judge_ms else None,
        "tokens_mean": [statistics.mean(t[0] for t in tokens), statistics.mean(t[1] for t in tokens)] if tokens else None,
        "cost_per_100": 100 * statistics.mean(cost) if cost else None,
        "reasons": {i: checks[i].get("reason") for i in flagged},
    }


def render(result: Dict[str, Any], title: str, off_label: str, on_label: str) -> str:
    off, on = result["off"], result["on"]
    lines = [
        f"# Answer check off vs on: {title}",
        "",
        f"Off: `{off_label}`. On: `{on_label}`. {result['items']} items answered in both runs.",
        "",
        "| | Check off | Check on |",
        "|---|---|---|",
        f"| Right value | {_pct(*off['value_ok'])} | {_pct(*on['value_ok'])} |",
        f"| Confident wrong answers | {_pct(*off['critical'])} | {_pct(*on['critical'])} |",
        f"| Wrong answers shown with no warning | {_pct(*off['silent_wrong'])} | {_pct(*on['silent_wrong'])} |",
        f"| Total time p50 / p95 | {_seconds(off['total_p50'])} / {_seconds(off['total_p95'])} "
        f"| {_seconds(on['total_p50'])} / {_seconds(on['total_p95'])} |",
        "",
        f"- Answers checked: {result['checked']} of {result['answered']} answered"
        + (f"; not checked: {', '.join(f'{k} {v}' for k, v in sorted(result['skipped'].items()))}" if result['skipped'] else ""),
        f"- Verdicts: {', '.join(f'{k} {v}' for k, v in sorted(result['verdicts'].items()))}; flagged {result['flagged']}",
        f"- Catch rate (wrong answers flagged): {_pct(*result['catch'])}",
        f"- False alarm rate (right answers flagged): {_pct(*result['false_alarm'])}",
        f"- Judge step: p50 {_seconds(result['judge_p50'])}, p95 {_seconds(result['judge_p95'])}",
    ]
    if result["tokens_mean"]:
        t = result["tokens_mean"]
        lines.append(f"- Judge tokens per answer: {t[0]:.0f} in, {t[1]:.0f} out; about "
                     f"${result['cost_per_100']:.2f} per 100 answers")
    lines += ["", "Wrong answers caught: " + (", ".join(result["caught_ids"]) or "none"),
              "", "Wrong answers missed: " + (", ".join(result["missed_ids"]) or "none"),
              "", "Right answers flagged: " + (", ".join(result["false_alarm_ids"]) or "none"), "",
              "## Judge's reasons for the flagged answers", ""]
    lines += [f"- {i}: {reason}" for i, reason in sorted(result["reasons"].items())]
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.answer_check", description=__doc__.splitlines()[0])
    parser.add_argument("--off", required=True, help="report of the run with ANSWER_JUDGE off")
    parser.add_argument("--on", required=True, help="report of the run with ANSWER_JUDGE on")
    parser.add_argument("--cache", required=True, help="the answer cache the on run wrote")
    parser.add_argument("--title", default="")
    parser.add_argument("--out", help="write the Markdown here (and the numbers next to it as .json)")
    args = parser.parse_args(argv)
    off, on = _load(args.off), _load(args.on)
    result = compare(off, on, _records(args.cache, on["run"]["answer_config"]))
    text = render(result, args.title or on["label"], off["label"], on["label"])
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        out.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    # Windows consoles default to cp1252, which has no "≤".
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
