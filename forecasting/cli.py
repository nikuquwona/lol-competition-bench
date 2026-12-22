"""Operator workflow for community-contributed event predictions."""
import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from forecasting.core import compile_task, load, question, record_prediction, score, settle, write_once, ID, PROBABILITY_PROTOCOL, LEGACY_PROTOCOL, top_choice_correct
from evaluation.cli.search import PROVIDERS, CREDENTIALS
from forecasting.native import ONLINE_AGENTS as AGENTS, native_run
from forecasting.integrity import classify


def now():
    return datetime.now(timezone.utc).isoformat()


def aggregate(root):
    rows = []
    for path in sorted(root.glob("*/question.json")):
        q = question(load(path))
        outcome = path.parent / "outcome.json"
        answer = settle(q, load(outcome))["answer"] if outcome.exists() else None
        for receipt in sorted((path.parent / "predictions").glob("*.json")):
            p = load(receipt)
            p["configuration"].setdefault("prediction_protocol", LEGACY_PROTOCOL)
            integrity = classify(path.parent, receipt, p, q)
            rows.append(dict(**p, integrity=integrity, dataset=q["dataset"], event=q["event"], category=q["category"], dimensions=q.get("dimensions", {}),
                             answer=answer, top_choice_correct=top_choice_correct(p["prediction"], q["options"], answer) if answer else None, reward=score(p["prediction"], q["options"], answer) if answer else None))
    groups = {}
    seen = set()
    for row in sorted(rows, key=lambda r: r["submitted_at"]):
        identity = (row["question_id"], json.dumps(row["configuration"], sort_keys=True))
        if identity in seen:
            continue
        seen.add(identity)
        configuration = row["configuration"]
        for dimension, value in (("all", "*"), ("dataset", row["dataset"]), ("category", row["category"]), *sorted(row["dimensions"].items())):
            key = (json.dumps(configuration, sort_keys=True), dimension, value)
            group = groups.setdefault(key, {"configuration": configuration, "dimension": dimension, "value": value, "submitted": 0, "settled": 0, "sum": 0, "eligible": 0, "eligible_sum": 0, "contaminated": 0, "question_ids": [], "scored_question_ids": []})
            group["submitted"] += 1
            group["question_ids"].append(row["question_id"])
            if row["reward"] is not None:
                group["settled"] += 1
                group["scored_question_ids"].append(row["question_id"])
                group["sum"] += row["reward"]
                if row["integrity"]["eligible"]:
                    group["eligible"] += 1
                    group["eligible_sum"] += row["reward"]
                if row["integrity"]["status"] == "contaminated":
                    group["contaminated"] += 1
    for g in groups.values():
        total = g.pop("sum")
        eligible_total = g.pop("eligible_sum")
        g["diagnostic_mean_reward"] = total / g["settled"] if g["settled"] else None
        g["mean_reward"] = eligible_total / g["eligible"] if g["eligible"] else None
        g["question_ids"].sort()
        g["scored_question_ids"].sort()
    return {"leaderboard": list(groups.values()), "cases": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", type=Path, default=Path(".work/forecasts"))
    sub = p.add_subparsers(dest="action", required=True)
    add = sub.add_parser("add")
    add.add_argument("file", type=Path)
    for name in ("run", "settle"):
        s = sub.add_parser(name)
        s.add_argument("id")
        if name == "settle":
            s.add_argument("file", type=Path)
        else:
            s.add_argument("--entrant", required=True)
            s.add_argument("--model", default="deepseek-v4-pro")
            s.add_argument("--harness", choices=sorted(AGENTS), default="codex")
            s.add_argument("--search-provider", choices=sorted(CREDENTIALS), default="deepseek")
            s.add_argument("--fixture", action="store_true")
    batch = sub.add_parser("batch", help="Execute a registered, label-blind sample")
    batch.add_argument("--count", type=int, default=20)
    batch.add_argument("--entrant", default="deepseek-codex")
    batch.add_argument("--model", default="deepseek-v4-pro")
    batch.add_argument("--harness", choices=sorted(AGENTS), default="codex")
    batch.add_argument("--search-provider", choices=sorted(CREDENTIALS), default="deepseek")
    batch.add_argument("--workers", type=int, default=2)
    batch.add_argument("--fixture", action="store_true")
    sub.add_parser("report")
    dashboard = sub.add_parser("dashboard")
    dashboard.add_argument("--out", type=Path, default=Path(".work/forecast-dashboard.html"))
    a = p.parse_args()
    root = a.store.resolve()
    if a.action == "batch":
        from forecasting.batch import execute
        from forecasting.dashboard import CATALOG
        result = execute(root, CATALOG, a.count, a.entrant, a.model, a.harness,
                         a.search_provider, a.workers, a.fixture)
        print(json.dumps(result, indent=2))
        if any(status != "submitted" for status in result.values()):
            raise SystemExit(1)
        return
    if a.action == "add":
        q = question(load(a.file))
        case = root / q["id"]
        case.mkdir(parents=True, exist_ok=False)
        write_once(case / "question.json", q)
        compile_task(q, case / "task")
        print(case)
        return
    if a.action == "dashboard":
        from forecasting.dashboard import render
        render(root, a.out.resolve())
        print(a.out.resolve())
        return
    if a.action == "report":
        print(json.dumps(aggregate(root), ensure_ascii=False, indent=2))
        return
    if not ID.fullmatch(a.id):
        raise ValueError("Invalid question ID")
    case = root / a.id
    q = question(load(case / "question.json"))
    if a.action == "settle":
        write_once(case / "outcome.json", settle(q, load(a.file)))
        print(case / "outcome.json")
        return
    if not ID.fullmatch(a.entrant):
        raise ValueError("Invalid entrant ID")
    receipt = case / "predictions" / (a.entrant + ".json")
    if receipt.exists():
        raise ValueError("Entrant has already submitted")
    if not shutil.which("harbor"):
        raise ValueError("Install Harbor 0.25.0")
    if not a.fixture and not os.getenv("DEEPSEEK_API_KEY"):
        raise ValueError("DEEPSEEK_API_KEY missing")
    provider = "fixture" if a.fixture else a.search_provider
    if not a.fixture and not os.getenv(CREDENTIALS[provider]):
        raise ValueError("Search provider credential missing")
    mode = "fixture" if a.fixture else "live"
    jobs = case / "runs" / a.entrant
    jobs.mkdir(parents=True, exist_ok=False)
    write_once(jobs / "attempt.json", {"status": "started", "started_at": now(), "model": a.model, "harness": a.harness, "search_provider": provider, "mode": mode, "prediction_protocol": PROBABILITY_PROTOCOL})
    pred, adapter = native_run(q, jobs, a.harness, a.model, provider, mode)
    config = {"model": a.model, "model_provider": "deepseek", "harness": a.harness,
              "search_provider": provider, "search_policy": PROVIDERS[provider], "mode": mode, "prediction_protocol": PROBABILITY_PROTOCOL,
              **adapter}
    receipt_data = record_prediction(q, pred, config, now())
    receipt_data["run"] = str(jobs.relative_to(case))
    write_once(receipt, receipt_data)
    write_once(jobs / "completed.json", {"submitted_at": receipt_data["submitted_at"]})
    print(receipt)


if __name__ == "__main__":
    main()
