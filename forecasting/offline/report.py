"""Self-contained report. The model gateway journal and hidden reference prices stay private."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import re
from pathlib import Path
from statistics import fmean

from markdown_it import MarkdownIt

from forecasting.core import load
from forecasting.offline.dataset import digest
from forecasting.offline.jobs import sealed
from forecasting.offline.review import aggregate
from forecasting.offline.scoring import read_submission
from forecasting.offline.usage import efficiency, measure, payment_required


ASSETS = Path(__file__).with_name("assets")
# Model output is untrusted. Images would cause network activity on page load.
_markdown = (MarkdownIt("commonmark", {"html": False, "breaks": True})
             .enable(["table", "strikethrough"]).disable("image"))
_markdown.validateLink = lambda url: url.lower().startswith(("https://", "http://"))


def safe_json(value):
    # The JSON is embedded in a script element; page contents and prompts are untrusted text.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    ).replace(">", "\\u003e").replace("&", "\\u0026")


def prose(text):
    return _markdown.render(text or "")


def trace_view(trial):
    path = trial / "agent/trajectory.json"
    if not path.exists():
        return None
    trace = load(path)
    steps = []
    start = next((datetime.fromisoformat(s["timestamp"]) for s in trace["steps"] if s.get("timestamp")), None)
    for step in trace["steps"]:
        # Keep observable actions, not private reasoning or raw system messages.
        message = step.get("message")
        if step["source"] == "system" or (step["source"] == "user" and isinstance(message, str)
                                          and message.strip().startswith("<environment_context>")):
            continue
        row = {"id": step["step_id"], "source": step["source"], "time": step.get("timestamp")}
        if start and row["time"]:
            row["elapsed"] = (datetime.fromisoformat(row["time"]) - start).total_seconds()
        if isinstance(message, str) and message:
            row.update(message=message, html=prose(message))
        row["tokens"] = {k: v for k, v in (step.get("metrics") or {}).items()
                         if k in {"prompt_tokens", "completion_tokens", "cached_tokens"}}
        # A parallel tool call can return out of order or have several result chunks.
        outputs = defaultdict(list)
        for result in (step.get("observation") or {}).get("results", []):
            content = result.get("content", "")
            outputs[result.get("source_call_id")].append(
                content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        row["tools"] = []
        for call in step.get("tool_calls", []):
            cid = call.get("tool_call_id")
            output = "\n".join(outputs.pop(cid, []))
            code = re.search(r"(?m)^(?:Process exited with code |Exit code: )(-?\d+)\s*$", output)
            row["tools"].append(dict(name=call["function_name"], args=call["arguments"], ref=cid,
                                     output=output, code=int(code[1]) if code else None))
        if outputs:
            row["observations"] = [s for chunks in outputs.values() for s in chunks]
        steps.append(row)
    return dict(session=trace.get("session_id"), schema=trace["schema_version"], steps=steps,
                origin=(trace.get("extra") or {}).get("origin"))


def judge_trace(directory, review, brief=None):
    """Verify saved request/response associations. Never reconstruct missing calls."""
    if review.get("harness") == "pi":
        from forecasting.offline.pi_judge import checked_trial, parse_grade
        points = aggregate(review["samples"], review["citations"], review.get("min_game_ids", 2))
        if review["points"] != points or review["rubric"] != sum(points):
            raise ValueError("Pi review disagrees with the majority vote")
        calls = []
        for i, row in enumerate(review["samples"]):
            sample = load(directory / f"sample-{i}.json")
            if sample["votes"] != row:
                raise ValueError("Pi sample differs from the final review")
            trial = checked_trial(directory, sample)
            if brief is not None and parse_grade(trial / "artifacts/app/grade.json", brief) != row:
                raise ValueError("Pi grade differs from saved votes")
            calls.append({**sample["call"], "trace": trace_view(trial),
                          "content": (trial / "artifacts/app/grade.json").read_text()})
        return dict(harness="pi", calls=calls)
    request_path = directory / "request.json"
    if not request_path.exists():
        return None
    request = load(request_path)
    fingerprint = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()
    calls = []
    for i, row in enumerate(review["samples"]):
        sample = load(directory / f"sample-{i}.json")
        if not isinstance(sample, dict):
            calls.append(None)
            continue
        call = sample["call"]
        if call["request_sha256"] != fingerprint or sample["votes"] != row:
            raise ValueError("Judge trace does not match its review")
        calls.append(call)
    return dict(request=request, calls=calls)


def review_dir(root, harness):
    if harness == "pi" or (harness is None and (root / "reviews-pi/policy.json").exists()):
        return root / "reviews-pi"
    return root / "reviews"


def collect(root, judge_harness=None):
    manifest, receipts = sealed(root)
    reviews = review_dir(root, judge_harness)
    latest = max((root / "scores").glob("*.json"), key=lambda p: int(p.stem), default=None)
    scores = load(latest) if latest else {}
    if scores and scores["receipts"] != digest(root / "receipts.json"):
        raise ValueError("Regrade does not belong to this job")
    cases = []
    for key in manifest["items"]:
        bundle = root / "frozen" / key
        q = load(bundle / "question.json")
        meta = load(bundle / "metadata.json")
        receipt = receipts[key]
        trial = root / "jobs/forecast" / receipt["trial"]
        app = trial / "artifacts/app"
        review = reviews / key / "result.json"
        result = scores.get("items", {}).get(key) or {}
        failure = receipt.get("failure")
        journal = root / "wire" / key / "model-context.jsonl"
        billing = bool(failure) and payment_required(journal)
        usage = receipt.get("usage")
        # sealed() verified the trace hash. The original receipt remains immutable.
        if (usage and usage["turns"] and usage["tokens"] is None and receipt.get("atif_sha256")
                and manifest["harness"] in ("codex", "pi")):
            checked = measure(journal, sealed_trace=load(trial / "agent/trajectory.json"))
            if checked.get("atif_turns") and checked["turns"] == usage["turns"]:
                usage = checked
        cases.append(dict(id=key, event=q["event"], domain=meta["domain"], as_of=q["as_of"],
                          task_group=meta.get("task_group"), category=meta.get("category"), phase=meta.get("phase"),
                          cutoff=q["cutoff"], submitted=receipt["submitted_at"],
                          before_cutoff=receipt["before_cutoff"], needs_brief=meta["needs_brief"],
                          instruction=(bundle / "instruction.md").read_text(),
                          failure=failure, payment_required=billing, call_limit=receipt.get("call_limit"), options=q["options"],
                          probabilities=None if failure else read_submission(app / "prediction.json", q)["probabilities"],
                          brief=(app / "brief.md").read_text() if meta["needs_brief"] and not failure else None,
                          review=load(review) if review.is_file() else None,
                          winner=(result.get("outcome") or {}).get("answer"),
                          rewards=result.get("rewards", {}), trace=trace_view(trial),
                          calls=receipt.get("calls", 0), usage=usage))
        if key in manifest.get("replaced_failures", ()):
            cases[-1]["rerun"] = True
    metrics = {}
    for field in ["accuracy", "brier_reward", "hybrid_log", "rubric"]:
        values = [(c["review"] or {}).get(field) if field == "rubric" else c["rewards"].get(field) for c in cases]
        valid = [x for x in values if x is not None]
        metrics[field] = dict(mean=fmean(valid) if valid else None, n=len(valid))
    if any(c["usage"] for c in cases):
        metrics.update(efficiency(cases))
    return dict(dataset=manifest["dataset"], snapshot=manifest["snapshot"], harness=manifest["harness"],
                model=manifest["model"], version=next((r["version"] for r in receipts.values() if "version" in r), None),
                reconstructed=manifest["reconstructed"], policy=manifest["policy"],
                metrics=metrics, cases=cases, graded_job=scores.get("job"))


def report(root, compare=(), judge_harness=None):
    # Keep the evidence protocol consistent across leaderboard rows.
    if judge_harness is None and any((r / "reviews-pi/policy.json").exists() for r in [root, *compare]):
        judge_harness = "pi"
    runs = [collect(r, judge_harness) for r in [root, *compare]]
    primary = runs[0]
    judges = {(r.get("harness", "direct"), r.get("version"), r["model"], r.get("simulated", False))
              for run in runs for case in run["cases"] if (r := case["review"])}
    if len(judges) > 1:
        raise ValueError("Compare only reviews from the same judge configuration")
    reference = load(root / "manifest.json")["items"]
    for directory, other in zip(compare, runs[1:]):
        compared = load(directory / "manifest.json")["items"]
        if any(other[k] != primary[k] for k in ("dataset", "snapshot", "policy")) or (
                [c["id"] for c in other["cases"]] != [c["id"] for c in primary["cases"]]):
            raise ValueError("Compare only matching question sets")
        for case in primary["cases"]:
            if reference[case["id"]]["frozen"] != compared[case["id"]]["frozen"]:
                raise ValueError("Cannot compare different frozen inputs")
    summary = [{**run, "cases": [{k: v for k, v in case.items() if k != "trace"} for case in run["cases"]]}
               for run in runs]
    summary_json = json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    # The JSON export and sealed files retain the original Markdown.
    for directory, run in zip([root, *compare], runs):
        # Optional human timeline captions are scoped to an exact ATIF session.
        notes_path = directory / "trace_notes.json"
        notes = load(notes_path) if notes_path.exists() else {}
        for case in run["cases"]:
            if case["review"]:
                case["judge_trace"] = judge_trace(review_dir(directory, judge_harness) / case["id"], case["review"], case["brief"])
            trace = case["trace"]
            if trace and trace["session"] in notes:
                note = notes[trace["session"]]
                trace["highlight"] = note.get("highlight")
                for step in trace["steps"]:
                    step["caption"] = note.get("titles", {}).get(str(step["id"]))
            case["instruction_html"] = prose(case["instruction"])
            case["brief_html"] = prose(case["brief"])
            for sample in (case["review"] or {}).get("samples", []):
                for vote in sample:
                    vote["html"] = prose(vote["reason"])
    template = (ASSETS / "dashboard.html").read_text()
    for name in ("dashboard.css", "leaderboard.js", "dashboard.js"):
        template = template.replace("{{" + name + "}}", (ASSETS / name).read_text())
    page = template.replace("__RUNS__", safe_json(runs))
    output = root / "dashboard.html"
    (root / "summary.json").write_text(summary_json)
    output.write_text(page)
    (root / "ATIF.html").write_text(page.replace('data-start="overview"', 'data-start="trace"', 1))
    (root / "Judge.html").write_text(page.replace('data-start="overview"', 'data-start="judge"', 1))
    return output
