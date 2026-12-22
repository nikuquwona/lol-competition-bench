"""Numeric scoring only. This file and probability.py also run inside /tests."""
from datetime import datetime, timedelta
import json
import math
from pathlib import Path

if __package__:
    from forecasting.probability import prediction, score, top_choice_correct
else:
    from probability import prediction, score, top_choice_correct


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON key")
    return obj


def read_submission(path, q):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a small regular file")
    value = json.loads(path.read_text(), object_pairs_hook=unique)
    return prediction(value, q["options"], allow_legacy=False)


def market(q, ref):
    start = datetime.fromisoformat(ref["observed_at"])
    seconds = ref["bucket_seconds"]
    if (ref["question_id"] != q["id"] or not ref["sources"] or start.tzinfo is None
            or type(seconds) is not int or seconds <= 0
            or start + timedelta(seconds=seconds) > datetime.fromisoformat(q["as_of"])):
        raise ValueError("Reference must match the question and precede the information cutoff")
    return prediction({"probabilities": ref["p"]}, q["options"], allow_legacy=False)["probabilities"]


def grade(q, submission, settlement):
    opts = q["options"]
    p = prediction(submission, opts, allow_legacy=False)["probabilities"]
    outcome = settlement["outcome"]
    if outcome is None:
        return {"valid": 1, "settled": 0}
    y = outcome["answer"]
    if outcome["question_id"] != q["id"] or y not in opts:
        raise ValueError("Mismatched outcome")
    result = dict(valid=1, settled=1, accuracy=top_choice_correct(submission, opts, y),
                  brier_reward=score(submission, opts, y))
    if settlement["reference"] is not None:
        r = market(q, settlement["reference"])
        weight, eps = settlement["lambda"], settlement["epsilon"]
        if not (0 <= weight <= 1 and 0 < eps < 1 / len(opts)):
            raise ValueError("Invalid log score policy")
        z = math.fsum(max(eps, x) for x in p.values())
        logs = {k: math.log(max(eps, x) / z) for k, x in p.items()}
        result["hybrid_log"] = weight * logs[y] + (1 - weight) * math.fsum(r[k]*logs[k] for k in opts)
    return result


def verify(app, evidence, tests, output):
    q = json.loads((evidence / "question.json").read_text())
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
    verify(Path("/app"), Path("/evidence"), Path("/tests"), Path("/logs/verifier"))
