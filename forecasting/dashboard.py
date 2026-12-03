"""Build a self-contained, interactive local dashboard from question and run records."""
import base64
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from forecasting.cli import aggregate
from forecasting.core import load, question, settle

CATALOG = Path(__file__).resolve().parents[1] / "datasets/forecasting"
TEMPLATE = Path(__file__).with_name("dashboard.html")


def relative_link(path, output):
    return quote(Path(os.path.relpath(path, output.parent)).as_posix(), safe="/.:-_")


def safe_json(value):
    # The JSON is embedded in a script element; page contents and prompts are untrusted text.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    ).replace(">", "\\u003e").replace("&", "\\u0026")


def body(row):
    try:
        return json.loads(base64.b64decode(row["body_b64"]).decode())
    except (ValueError, KeyError, TypeError, UnicodeError):
        return None


def run_details(directory, output):
    details = {"links": {}, "searches": [], "steps": [], "metrics": {}, "duration": None}
    if not directory.is_dir():
        return details
    trajectories = sorted(directory.rglob("trajectory.json"))
    if trajectories:
        trajectory = load(trajectories[0])
        details["links"]["ATIF trajectory"] = relative_link(trajectories[0], output)
        details["metrics"] = trajectory.get("final_metrics") or {}
        details["atif"] = {"schema_version": trajectory.get("schema_version"),
                           "session_id": trajectory.get("session_id"),
                           "agent": trajectory.get("agent")}
        details["steps"] = [
            {k: step[k] for k in ("step_id", "timestamp", "source", "model_name", "message", "reasoning_content", "reasoning_effort", "llm_call_count", "tool_calls", "observation", "metrics") if k in step}
            for step in trajectory.get("steps", [])
        ]
    journals = sorted(directory.rglob("model-context.jsonl"))
    if journals:
        details["links"]["Gateway journal"] = relative_link(journals[0], output)
        calls = {}
        model_calls = 0
        clock_changes = 0
        clock_audited = 0
        with journals[0].open(errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") == "request":
                    route = row.get("route", "")
                    if route in ("/bench/search", "/bench/fetch"):
                        calls[row["call_id"]] = {"route": route.rsplit("/", 1)[-1], "request": body(row), "timestamp": row.get("timestamp")}
                    elif row.get("provider") != "policy":
                        model_calls += 1
                        if isinstance(row.get("clock_changes"), dict):
                            clock_audited += 1
                            clock_changes += sum(value for key, value in row["clock_changes"].items() if key != "client_trace_metadata_removed")
                elif row.get("type") == "response" and row.get("call_id") in calls:
                    item = calls[row["call_id"]]
                    item["status"] = row.get("status")
                    result = body(row)
                    if isinstance(result, dict):
                        # Show actual evidence metadata and snippets, not all cached document bodies.
                        item["results"] = [{k: v.get(k) for k in ("title", "url", "date", "snippet")} for v in result.get("results", []) if isinstance(v, dict)]
                        if isinstance(result.get("document"), dict):
                            item["document"] = {k: result["document"].get(k) for k in ("title", "url", "date", "snippet")}
                        item["as_of"] = result.get("as_of")
        details["searches"] = list(calls.values())
        details["model_calls"] = model_calls
        details["clock_audited"] = clock_audited
        details["clock_changes"] = clock_changes
    for filename in ("cli-events.log", "instruction.md"):
        files = sorted(directory.rglob(filename))
        if files:
            details["links"][filename] = relative_link(files[0], output)
    for p in sorted(directory.glob("*/result.json")):
        data = load(p)
        try:
            start = datetime.fromisoformat(data["started_at"])
            finish = datetime.fromisoformat(data["finished_at"])
            details["duration"] = max(0, round((finish - start).total_seconds(), 1))
            break
        except (KeyError, TypeError, ValueError):
            continue
    return details


def collect(root, output, catalog=CATALOG):
    catalog_questions = {}
    if catalog.is_dir():
        for path in sorted(catalog.rglob("*.question.json")):
            q = question(load(path))
            outcome_path = path.with_name(path.name.replace(".question.json", ".outcome.json"))
            outcome = settle(q, load(outcome_path)) if outcome_path.is_file() else None
            catalog_questions[q["id"]] = {"question": q, "outcome": outcome, "imported": False}
    local = {}
    for path in sorted(root.glob("*/question.json")):
        q = question(load(path))
        # Backfill display-only taxonomy for unchanged questions imported before the taxonomy.
        catalog_q = catalog_questions.get(q["id"], {}).get("question", {})
        if "dimensions" not in q and {k: v for k, v in catalog_q.items() if k != "dimensions"} == q and "dimensions" in catalog_q:
            q = {**q, "dimensions": catalog_q["dimensions"]}
        outcome_path = path.parent / "outcome.json"
        outcome = settle(q, load(outcome_path)) if outcome_path.exists() else None
        catalog_questions[q["id"]] = {"question": q, "outcome": outcome, "imported": True}
        local[q["id"]] = path.parent
    report = aggregate(root)
    rows = []
    for row in report["cases"]:
        directory = None
        if row.get("run"):
            candidate = (local[row["question_id"]] / row["run"]).resolve()
            if candidate.is_relative_to(local[row["question_id"]].resolve()):
                directory = candidate
        rows.append({**row, "details": run_details(directory, output) if directory else {}})
    attempts = []
    for qid, case in local.items():
        submitted = {r.get("run") for r in rows if r["question_id"] == qid}
        for file in sorted((case / "runs").glob("*/attempt.json")):
            data = load(file)
            rel = file.parent.relative_to(case).as_posix()
            if rel in submitted:
                continue
            results = list(file.parent.glob("*/*/result.json"))
            failed = (file.parent / "failed.json").exists()
            if not failed:
                for result in results:
                    try:
                        failed |= bool(load(result).get("exception_info"))
                    except (ValueError, OSError):
                        pass
            attempts.append({"question_id": qid, "configuration": {k: data.get(k) for k in ("model", "harness", "search_provider", "mode", "prediction_protocol")}, "status": "failed" if failed else "no submission", "started_at": data.get("started_at"), "run": rel})
    return {
        "questions": sorted(catalog_questions.values(), key=lambda r: (r["question"]["as_of"], r["question"]["id"])),
        "rows": rows,
        "attempts": attempts,
        "generated_at": datetime.now().astimezone().isoformat(),
        "leaderboard": report["leaderboard"],
        "batch": load(root / "batch.json") if (root / "batch.json").is_file() else None,
        "audit": load(root / "audit.json") if (root / "audit.json").is_file() else None,
        "archive_coverage": load(root / "archive-coverage.json") if (root / "archive-coverage.json").is_file() else None,
    }


def render(root, output):
    payload = collect(root, output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".pending")
    temporary.write_text(TEMPLATE.read_text().replace("/*__BENCH_DATA__*/", safe_json(payload)))
    temporary.replace(output)
