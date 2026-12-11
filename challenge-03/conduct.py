"""Scoring and budgeting rules for the Nice List Terminal."""
def score_deeds(deeds):
    return sum(deed["points"] for deed in deeds)


def score_band(score):
    if score < 40:
        return "naughty"
    if score > 60:
        return "nice"
    return "grey"


def verdict_record(child, score, verdict, decider):
    if verdict not in {"nice", "naughty"}:
        raise ValueError("The terminal accepts only nice or naughty verdicts")
    return {"childId": child["childId"], "child": child["child"], "score": score,
            "band": score_band(score), "verdict": verdict, "decidedBy": decider,
            "giftBudget": 100 if verdict == "nice" else 0}
