"""Offline verification of a registered forecast batch and its captured evidence.

The audit checks explicit protocol invariants, not whether a model unknowingly
memorized an outcome or whether published pages were later updated.
"""
import argparse
import base64
from collections import Counter
from datetime import timezone
import hashlib
import json
from pathlib import Path
import re

from evaluation.cli.search import archive_before, cutoff_date, published_before_day
from forecasting.core import top_choice_correct, LEGACY_PROTOCOL, load, question, stamp, settle, score
from forecasting.dashboard import CATALOG
from forecasting.integrity import classify


def decode(row):
    if row.get("truncated") or not row.get("body_b64"):
        return None
    raw = base64.b64decode(row["body_b64"], validate=True)
    if len(raw) != row["body_bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError("Journal entity hash mismatch")
    return json.loads(raw)


def dates_in_context(body):
    """Known harness-generated date fields only, not facts in task/evidence."""
    for message in body.get("input", []) if isinstance(body.get("input"), list) else []:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        for part in message.get("content", []):
            text = part.get("text", "") if isinstance(part, dict) else ""
            if text.startswith("<environment_context>"):
                yield from re.findall(r"<current_date>(\d{4}-\d{2}-\d{2})</current_date>", text)
    for message in body.get("messages", []):
        if not isinstance(message, dict) or message.get("role") not in {"system", "user"}:
            continue
        content = message.get("content")
        parts = content if isinstance(content, list) else [{"text": content}]
        for part in parts:
            text = part.get("text", "") if isinstance(part, dict) else ""
            if isinstance(text, str) and (text.startswith("# Environment\n") or text.strip().startswith("<system-reminder>")):
                yield from re.findall(r"Today's date is (\d{4}-\d{2}-\d{2})", text)


def audit(root, catalog=CATALOG):
    manifest = load(root / "batch.json")
    catalog_paths = {}
    for p in catalog.rglob("*.question.json"):
        catalog_paths[load(p)["id"]] = p
    issues = []
    stats = Counter()
    cases = []
    for row in manifest["cases"]:
        qid = row["id"]
        case = root / qid
        counts = Counter()
        errors = []
        entry = {"id": qid, "status": "unknown", "counts": counts, "issues": errors}
        cases.append(entry)
        try:
            q = question(load(case / "question.json"))
            path = catalog_paths[qid]
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["question_sha256"] or load(path) != q:
                errors.append("Registered question differs from catalog hash")
            path = case / "predictions" / (manifest["entrant"] + ".json")
            if not path.is_file():
                entry["status"] = "no submission"
                errors.append("Missing prediction")
                continue
            receipt = load(path)
            config = receipt["configuration"]
            integrity = classify(case, path, receipt, q)
            entry["integrity"] = integrity["status"]
            counts["rating_eligible"] += int(integrity["eligible"])
            counts["confirmed_contaminated"] += int(integrity["status"] == "contaminated")
            counts["unverified_replays"] += int(integrity["status"] == "unverified_replay")
            for key in ("model", "harness", "search_provider", "mode"):
                if config.get(key) != manifest[key]:
                    errors.append("Receipt configuration mismatch: " + key)
            if config.get("prediction_protocol", LEGACY_PROTOCOL) != manifest.get("prediction_protocol", LEGACY_PROTOCOL):
                errors.append("Receipt prediction protocol mismatch")
            if config.get("clock_policy") != "process-clock+context-normalization-v1":
                errors.append("Missing supported clock policy")
            outcome_path = case / "outcome.json"
            if outcome_path.is_file():
                o = settle(q, load(outcome_path))
                entry["reward"] = score(receipt["prediction"], q["options"], o["answer"])
                counts["settled"] += 1
                counts["diagnostic_correct"] += top_choice_correct(receipt["prediction"], q["options"], o["answer"])
            else:
                errors.append("Missing outcome")
            counts["submitted"] += 1
            run = (case / receipt["run"]).resolve()
            if not run.is_relative_to(case.resolve()):
                raise ValueError("Run path outside case")
            if len(list(run.rglob("trajectory.json"))) != 1:
                errors.append("Missing or ambiguous ATIF")
            else:
                from harbor.models.trajectories import Trajectory
                Trajectory.model_validate_json(next(run.rglob("trajectory.json")).read_text())
                counts["atif"] += 1
            snapshot = load(run / "task-spec/environment/snapshot.json")
            if snapshot != {"forecast_question": {k: v for k, v in q.items() if k not in {"source", "dimensions"}}}:
                errors.append("Unexpected task snapshot")
            calls = {}
            retrieved = {}
            expected = stamp(q["as_of"]).astimezone(timezone.utc).date().isoformat()
            for line in (run / "gateway/model-context.jsonl").read_text().splitlines():
                event = json.loads(line)
                call_id = event["call_id"]
                if event["type"] == "request":
                    calls[call_id] = event
                    route = event["route"]
                    if event["provider"] == "policy":
                        counts["policy_denials"] += 1
                        continue
                    body = decode(event)
                    if body is None:
                        counts["incomplete_entities"] += 1
                        errors.append("Unverifiable request entity")
                        continue
                    if route in ("/bench/search", "/bench/fetch"):
                        counts[route.rsplit("/", 1)[-1]] += 1
                        if route == "/bench/search" and config["search_provider"] in {"deepseek", "deepseek-archive"}:
                            if not body.get("query", "").endswith(" before:" + cutoff_date(q["as_of"])):
                                errors.append("Missing enforced search cutoff")
                    else:
                        counts["model_calls"] += 1
                        if not isinstance(event.get("clock_changes"), dict):
                            errors.append("Missing request clock audit")
                        else:
                            counts["clock_audited"] += 1
                            counts["date_corrections"] += sum(v for k, v in event["clock_changes"].items() if k != "client_trace_metadata_removed")
                        dates = list(dates_in_context(body))
                        if config["harness"] == "codex" and not dates:
                            errors.append("Expected Codex environment context not found")
                        if any(d != expected for d in dates):
                            errors.append("Unexpected recognized harness date")
                elif event["type"] == "response" and call_id in calls:
                    req = calls[call_id]
                    if event.get("status") != 200:
                        counts["non_200_responses"] += 1
                    route = req["route"]
                    if route in ("/bench/search", "/bench/fetch") and event.get("status") == 200:
                        result = decode(event)
                        if result is None:
                            errors.append("Unverifiable search response")
                            continue
                        docs = result.get("results", []) if route == "/bench/search" else [result.get("document")]
                        if result.get("as_of") != q["as_of"]:
                            errors.append("Search response observation mismatch")
                        for doc in docs:
                            if not isinstance(doc, dict) or not (archive_before(doc, q["as_of"]) if config["search_provider"] == "deepseek-archive" else published_before_day(doc, q["as_of"])):
                                errors.append("Evidence outside publication-date boundary")
                            if isinstance(doc, dict):
                                retrieved.setdefault((call_id, doc.get("url")), []).append(doc)
                            counts["evidence_documents"] += 1
            if integrity["status"] == "contaminated":
                for ev in integrity["evidence"]:
                    docs = retrieved.get((ev.get("call_id"), ev.get("url")), [])
                    if not any(ev.get("excerpt") and ev["excerpt"] in (d.get("snippet") or d.get("content") or "") for d in docs):
                        errors.append("Contamination review evidence not found in journal")
            if counts["model_calls"] == 0:
                errors.append("No model requests")
            entry["status"] = "protocol_verified" if not errors else "review"
        except (OSError, ValueError, KeyError, TypeError) as e:
            errors.append(f"Invalid artifacts: {type(e).__name__}")
            entry["status"] = "review"
        finally:
            stats.update(counts)
            if errors:
                issues.extend({"id": qid, "issue": e} for e in sorted(set(errors)))
    return {"protocol": "artifact-audit-v1", "registered": len(cases), "protocol_verified": sum(c["status"] == "protocol_verified" for c in cases),
            "counts": dict(stats), "cases": cases, "issues": issues,
            "limitations": ["Not a proof of historical page versions", "Not a check for pretraining contamination", "Known harness metadata only", "Protocol verification is not rating eligibility"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("store", type=Path)
    a = p.parse_args()
    result = audit(a.store.resolve())
    print(json.dumps(result, indent=2))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
