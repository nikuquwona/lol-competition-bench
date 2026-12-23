"""Standalone verifier shared by Harbor and the host."""
from datetime import datetime, timedelta
import json
import math
from pathlib import Path

def prediction(p, options):
    if not isinstance(p, dict) or set(p) != {"probabilities"}:
        raise ValueError("Prediction must contain probabilities for all options")
    probs = p["probabilities"]
    if not isinstance(probs, dict) or set(probs) != set(options):
        raise ValueError("Probability keys must match all listed options")
    if any(type(v) not in (int, float) or not 0 <= v <= 1 or not math.isfinite(v) for v in probs.values()):
        raise ValueError("Probabilities must be finite numbers between 0 and 1")
    total = sum(probs.values())
    if not math.isclose(total, 1.0, rel_tol=0, abs_tol=1e-6):
        raise ValueError("Probabilities must sum to 1")
    return {"probabilities": {k: probs[k] / total for k in options}}


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON key")
    return obj


def read_submission(path, q):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a small regular file")
    value = json.loads(path.read_text(), object_pairs_hook=unique)
    return prediction(value, q["options"])


def market(q, ref):
    start = datetime.fromisoformat(ref["observed_at"])
    seconds = ref["bucket_seconds"]
    if (ref["question_id"] != q["id"] or not ref["sources"] or start.tzinfo is None
            or type(seconds) is not int or seconds <= 0
            or start + timedelta(seconds=seconds) > datetime.fromisoformat(q["as_of"])):
        raise ValueError("Reference must match the question and precede the information cutoff")
    return prediction({"probabilities": ref["p"]}, q["options"])["probabilities"]


def grade(q, submission, settlement):
    opts = q["options"]
    p = prediction(submission, opts)["probabilities"]
    outcome = settlement["outcome"]
    if outcome is None:
        return {"valid": 1, "settled": 0}
    y = outcome["answer"]
    if outcome["question_id"] != q["id"] or y not in opts:
        raise ValueError("Mismatched outcome")
    best = max(p.values())
    tied = sum(v == best for v in p.values())
    result = dict(valid=1, settled=1, accuracy=int(p[y] == best) / tied,
                  brier_reward=1 - 0.5 * sum((v - int(k == y)) ** 2 for k, v in p.items()))
    if settlement["reference"] is not None:
        r = market(q, settlement["reference"])
        weight, eps = settlement["lambda"], settlement["epsilon"]
        if not (0 <= weight <= 1 and 0 < eps < 1 / len(opts)):
            raise ValueError("Invalid log score policy")
        z = math.fsum(max(eps, x) for x in p.values())
        logs = {k: math.log(max(eps, x) / z) for k, x in p.items()}
        result["hybrid_log"] = weight * logs[y] + (1 - weight) * math.fsum(r[k]*logs[k] for k in opts)
    return result


def verify(app, tests, output):
    q = json.loads((tests / "question.json").read_text())
    settlement = json.loads((tests / "settlement.json").read_text())
    try:
        submission = read_submission(app / "prediction.json", q)
    except (OSError, ValueError, RecursionError):
        result = {"valid": 0}
    else:
        result = grade(q, submission, settlement)
    output.mkdir(parents=True, exist_ok=True)
    (output / "reward.json").write_text(json.dumps(result, allow_nan=False) + "\n")


if __name__ == "__main__":
    verify(Path("/app"), Path("/tests"), Path("/logs/verifier"))
