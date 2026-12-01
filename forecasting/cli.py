"""Operator workflow for community-contributed event predictions."""
import argparse
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from forecasting.core import compile_task, load, question, record_prediction, score, settle, write_once, ID
from evaluation.cli.search import PROVIDERS, CREDENTIALS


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
            rows.append(dict(**p, dataset=q["dataset"], event=q["event"], category=q["category"],
                             answer=answer, reward=score(p["prediction"], q["options"], answer) if answer else None))
    groups = {}
    seen = set()
    for row in sorted(rows, key=lambda r: r["submitted_at"]):
        identity = (row["question_id"], json.dumps(row["configuration"], sort_keys=True))
        if identity in seen:
            continue
        seen.add(identity)
        configuration = row["configuration"]
        for dimension, value in (("all", "*"), ("dataset", row["dataset"]), ("category", row["category"])):
            key = (json.dumps(configuration, sort_keys=True), dimension, value)
            group = groups.setdefault(key, {"configuration": configuration, "dimension": dimension, "value": value, "submitted": 0, "settled": 0, "sum": 0, "question_ids": [], "scored_question_ids": []})
            group["submitted"] += 1
            group["question_ids"].append(row["question_id"])
            if row["reward"] is not None:
                group["settled"] += 1
                group["scored_question_ids"].append(row["question_id"])
                group["sum"] += row["reward"]
    for g in groups.values():
        g["mean_reward"] = g.pop("sum") / g["settled"] if g["settled"] else None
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
            s.add_argument("--harness", choices=["codex", "claude", "pi", "kimi"], default="codex")
            s.add_argument("--search-provider", choices=sorted(CREDENTIALS), default="deepseek")
            s.add_argument("--fixture", action="store_true")
    sub.add_parser("report")
    dashboard = sub.add_parser("dashboard")
    dashboard.add_argument("--out", type=Path, default=Path(".work/forecast-dashboard.html"))
    a = p.parse_args()
    root = a.store.resolve()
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
    write_once(jobs / "attempt.json", {"status": "started", "started_at": now(), "model": a.model, "harness": a.harness, "search_provider": provider, "mode": mode})
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "BENCH_CLI": a.harness, "BENCH_MODEL": a.model,
           "BENCH_MODE": mode, "BENCH_SEARCH_PROVIDER": provider}
    subprocess.run(["harbor", "run", "-p", str(case / "task"),
                    "-a", "evaluation.cli.agent:CompetitionCLI", "--disable-verification",
                    "--agent-timeout-multiplier", "2", "--jobs-dir", str(jobs)], env=env, check=True)
    forecasts = list(jobs.rglob("artifacts/app/prediction.json"))
    runtimes = list(jobs.rglob("cli-run.json"))
    if len(forecasts) != 1 or len(runtimes) != 1:
        raise ValueError(f"Harbor did not return one valid submission; inspect {jobs}")
    pred, = forecasts
    run, = runtimes
    runtime = load(run)
    if (runtime["cli"], runtime["requested_model"], runtime["mode"], runtime["search_provider"]) != (a.harness, a.model, mode, provider):
        raise ValueError("Runtime configuration mismatch")
    config = {"model": a.model, "model_provider": "deepseek", "harness": a.harness,
              "harness_version": runtime["version"], "search_provider": provider,
              "search_policy": PROVIDERS[provider], "mode": mode}
    receipt_data = record_prediction(q, pred, config, now())
    receipt_data["run"] = str(jobs.relative_to(case))
    write_once(receipt, receipt_data)
    write_once(jobs / "completed.json", {"submitted_at": receipt_data["submitted_at"]})
    print(receipt)


if __name__ == "__main__":
    main()
