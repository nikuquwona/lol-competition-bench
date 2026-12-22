"""Shared probability protocol for the host and standalone Harbor verifier."""
import math


def prediction(p, options, *, allow_legacy=True):
    if allow_legacy and isinstance(p, dict) and set(p) == {"answer"} and p["answer"] in options:
        return p
    if not isinstance(p, dict) or set(p) != {"probabilities"}:
        raise ValueError("Prediction must contain probabilities for all options")
    probs = p["probabilities"]
    if not isinstance(probs, dict) or set(probs) != set(options):
        raise ValueError("Probability keys must match all listed options")
    if any(type(v) not in (int, float) or not 0 <= v <= 1 or not math.isfinite(v) for v in probs.values()):
        raise ValueError("Probabilities must be finite numbers between 0 and 1")
    if not math.isclose(sum(probs.values()), 1.0, rel_tol=0, abs_tol=1e-6):
        raise ValueError("Probabilities must sum to 1")
    return {"probabilities": {k: probs[k] / sum(probs.values()) for k in options}}


def score(p, options, outcome):
    p = prediction(p, options)
    if outcome not in options:
        raise ValueError("Unknown outcome")
    if "answer" in p:
        return int(p["answer"] == outcome)
    return 1 - 0.5 * sum((v - int(k == outcome)) ** 2 for k, v in p["probabilities"].items())


def top_choice_correct(p, options, outcome):
    p = prediction(p, options)
    if "answer" in p:
        return int(p["answer"] == outcome)
    probs = p["probabilities"]
    winners = [k for k, v in probs.items() if v == max(probs.values())]
    return int(outcome in winners) / len(winners)
