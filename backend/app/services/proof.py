"""The trial result a shop owner can check: what Decisionai said before 13 weeks it had not seen, against what really sold.
The result is shown whichever way it goes; when the simple rule was closer, the page says so."""
from __future__ import annotations

NEAR = 0.20         # a week counts as close when the forecast is within 20% of what sold
SAME = 0.5          # percentage points: a smaller gap between the two methods is a draw


def summary(p: dict | None) -> dict:
    if not p or not p.get("weeks"):
        return {"ready": False, "weeks_needed": 39}
    w = p["weeks"]
    sold = sum(x["actual"] for x in w)
    if sold <= 0:
        return {"ready": False, "weeks_needed": 39}
    miss = lambda k: round(sum(abs(x[k] - x["actual"]) for x in w) / sold * 100, 1)
    ours, simple = miss("forecast"), miss("simple")
    cats = sorted(p["categories"], key=lambda c: -c["actual"])
    for c in cats:
        c["closer"] = abs(c["forecast"] - c["actual"]) < abs(c["simple"] - c["actual"])
    return {"ready": True, "start": p["start"], "end": p["end"], "learned_weeks": p["learned_weeks"], "weeks": w, "categories": cats,
            "sold": round(sold), "said": round(sum(x["forecast"] for x in w)), "simple_said": round(sum(x["simple"] for x in w)),
            "error_pct": ours, "simple_error_pct": simple, "close_weeks": sum(abs(x["forecast"] - x["actual"]) <= NEAR * x["actual"] for x in w),
            "categories_closer": sum(c["closer"] for c in cats),
            "verdict": "draw" if abs(ours - simple) < SAME else "better" if ours < simple else "worse"}
