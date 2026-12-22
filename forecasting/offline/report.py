"""Self-contained report. The model gateway journal and hidden reference prices stay private."""
import json
from pathlib import Path
from statistics import fmean

from forecasting.core import load
from forecasting.dashboard import safe_json
from forecasting.offline.dataset import digest
from forecasting.offline.jobs import sealed
from forecasting.offline.scoring import read_submission


def trace_view(trial):
    path = trial / "agent/trajectory.json"
    if not path.exists():
        return None
    trace = load(path)
    steps = []
    for step in trace["steps"]:
        # Keep observable actions, not private reasoning or raw system messages.
        if step["source"] == "system":
            continue
        row = {"id": step["step_id"], "source": step["source"], "time": step.get("timestamp")}
        if step.get("tool_calls"):
            row["tools"] = [dict(name=c["function_name"], args=c["arguments"]) for c in step["tool_calls"]]
            row["observations"] = [str(x.get("content", ""))[:3000]
                                   for x in (step.get("observation") or {}).get("results", [])]
        elif isinstance(step.get("message"), str):
            row["message"] = step["message"][:3000]
        steps.append(row)
    return dict(session=trace.get("session_id"), schema=trace["schema_version"], steps=steps)


def collect(root):
    manifest, receipts = sealed(root)
    latest = max((root / "scores").glob("*.json"), key=lambda p: int(p.stem), default=None)
    scores = load(latest) if latest else {}
    if scores and scores["receipts"] != digest(root / "receipts.json"):
        raise ValueError("Regrade does not belong to this job")
    cases = []
    for key, item in manifest["items"].items():
        bundle = root / "frozen" / key
        q = load(bundle / "question.json")
        meta = load(bundle / "metadata.json")
        receipt = receipts[key]
        trial = root / "jobs/forecast" / receipt["trial"]
        app = trial / "artifacts/app"
        review = root / "reviews" / key / "result.json"
        result = scores.get("items", {}).get(key) or {}
        cases.append(dict(id=key, event=q["event"], domain=meta["domain"], as_of=q["as_of"],
                          cutoff=q["cutoff"], submitted=receipt["submitted_at"],
                          before_cutoff=receipt["before_cutoff"], needs_brief=meta["needs_brief"],
                          instruction=(bundle / "instruction.md").read_text(),
                          probabilities=read_submission(app / "prediction.json", q)["probabilities"],
                          brief=(app / "brief.md").read_text() if meta["needs_brief"] else None,
                          review=load(review) if review.is_file() else None,
                          winner=(result.get("outcome") or {}).get("answer"),
                          rewards=result.get("rewards", {}), trace=trace_view(trial),
                          calls=receipt.get("calls", 0)))
    metrics = {}
    for field in ["accuracy", "brier_reward", "hybrid_log", "rubric"]:
        values = [(c["review"] or {}).get(field) if field == "rubric" else c["rewards"].get(field) for c in cases]
        valid = [x for x in values if x is not None]
        metrics[field] = dict(mean=fmean(valid) if valid else None, n=len(valid))
    return dict(dataset=manifest["dataset"], snapshot=manifest["snapshot"], harness=manifest["harness"],
                model=manifest["model"], version=next(iter(receipts.values())).get("version"),
                reconstructed=manifest["reconstructed"], policy=manifest["policy"],
                metrics=metrics, cases=cases, graded_job=scores.get("job"))


def report(root, compare=()):
    runs = [collect(r) for r in [root, *compare]]
    primary = runs[0]
    for directory, other in zip(compare, runs[1:]):
        if any(other[k] != primary[k] for k in ("dataset", "snapshot", "policy")) or (
                [c["id"] for c in other["cases"]] != [c["id"] for c in primary["cases"]]):
            raise ValueError("Compare only matching question sets")
        for case in primary["cases"]:
            if hashes_for(root, case["id"]) != hashes_for(directory, case["id"]):
                raise ValueError("Cannot compare different frozen inputs")
    summary = [{**run, "cases": [{k: v for k, v in case.items() if k != "trace"} for case in run["cases"]]}
               for run in runs]
    (root / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    template = Path(__file__).with_name("dashboard.html").read_text()
    output = root / "dashboard.html"
    output.write_text(template.replace("__RUNS__", safe_json(runs)))
    return output


def hashes_for(root, key):
    return load(root / "manifest.json")["items"][key]["frozen"]
