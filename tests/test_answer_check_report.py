"""The off-vs-on comparison of the answer check (DAR-748) counts catches and false alarms on the scorer's columns."""

from evaluation.answer_check import compare, render


def _row(i, value_ok=True, critical=False, refused=False, flagged=False, seconds=10.0):
    return {"id": i, "value_ok": value_ok, "critical": critical, "refused": refused, "flagged": flagged,
            "uncited": False, "seconds": seconds}


def test_catch_and_false_alarm_rates():
    off = {"label": "off", "items": [_row("a"), _row("b", False, True), _row("c", False, True), _row("d", refused=True)]}
    on = {"label": "on", "items": [_row("a", seconds=12), _row("b", False, True, seconds=12),
                                   _row("c", False, True, flagged=True, seconds=12), _row("d", refused=True)]}

    def rec(check, ms=1500):
        return {"answer": {"check": check}, "timing_ms": {"judge": ms}}

    ok = {"checked": True, "verdict": "supported", "flagged": False, "tokens": [2000, 100]}
    bad = {"checked": True, "verdict": "not_supported", "flagged": True, "reason": "x", "tokens": [2000, 100]}
    records = {"a": rec(bad), "b": rec(bad, 2500), "c": rec(ok), "d": rec(None)}
    result = compare(off, on, records)
    assert result["catch"] == (1, 2) and result["caught_ids"] == ["b"]
    assert result["false_alarm"] == (1, 1)
    # c was already warned by the number flag; b is now flagged by the judge: no silent wrong answer is left.
    assert result["off"]["silent_wrong"] == (2, 4) and result["on"]["silent_wrong"] == (0, 4)
    assert result["judge_p50"] == 1500 and result["judge_p95"] == 2500
    assert abs(result["cost_per_100"] - 0.25) < 1e-9
    assert "Catch rate" in render(result, "t", "off", "on")
