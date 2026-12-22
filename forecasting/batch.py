"""Register, execute and settle a reproducible, label-blind forecast sample."""
import argparse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from forecasting.cli import now
from forecasting.core import ID, load, question, write_once, PROBABILITY_PROTOCOL
from forecasting.dashboard import CATALOG, render
from forecasting.native import ONLINE_AGENTS as AGENTS
from evaluation.cli.search import CREDENTIALS


def select(catalog, count):
    queues = defaultdict(deque)
    paths = {}
    for path in sorted(catalog.rglob("*.question.json")):
        q = question(load(path))
        if q["id"] in paths:
            raise ValueError("Duplicate catalog question ID")
        paths[q["id"]] = path
        queues[q["category"]].append(q["id"])
    if not 0 < count <= len(paths):
        raise ValueError("Sample size outside catalog")
    chosen = []
    while len(chosen) < count:
        for category in sorted(queues):
            if queues[category] and len(chosen) < count:
                chosen.append(paths[queues[category].popleft()])
    return chosen


def execute(root, catalog, count, entrant, model, harness, search, workers, fixture=False):
    if not ID.fullmatch(entrant) or not 1 <= workers <= 4:
        raise ValueError("Invalid entrant or concurrency")
    root.mkdir(parents=True, exist_ok=True)
    sources = select(catalog, count)
    cases = [{"id": load(p)["id"], "question_sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in sources]
    manifest = {"schema_version": 2, "prediction_protocol": PROBABILITY_PROTOCOL, "selection": "category-round-robin-v1", "cases": cases,
                "entrant": entrant, "model": model, "harness": harness, "search_provider": "fixture" if fixture else search,
                "mode": "fixture" if fixture else "live"}
    manifest_path = root / "batch.json"
    if manifest_path.exists():
        if load(manifest_path) != manifest:
            raise ValueError("Batch configuration or catalog changed")
    else:
        write_once(manifest_path, manifest)
    base = [sys.executable, "-m", "forecasting.cli", "--store", str(root)]
    for path, row in zip(sources, cases):
        case = root / row["id"]
        if not case.exists():
            subprocess.run([*base, "add", str(path)], check=True)
        elif load(case / "question.json") != load(path):
            raise ValueError("Imported question changed")

    def run(path, row):
        case = root / row["id"]
        receipt = case / "predictions" / (entrant + ".json")
        attempt = case / "runs" / entrant
        if not receipt.exists() and not attempt.exists():
            cmd = [*base, "run", row["id"], "--entrant", entrant, "--model", model, "--harness", harness,
                   "--search-provider", search] + (["--fixture"] if fixture else [])
            result = subprocess.run(cmd)
            if result.returncode:
                if attempt.exists():
                    write_once(attempt / "failed.json", {"finished_at": now(), "returncode": result.returncode})
                return row["id"], "failed"
        if not receipt.exists():
            return row["id"], "no submission"
        # Only ingest the labels after a prediction has been recorded.
        outcome = path.with_name(path.name.replace(".question.json", ".outcome.json"))
        if outcome.is_file() and not (case / "outcome.json").exists():
            subprocess.run([*base, "settle", row["id"], str(outcome)], check=True)
        return row["id"], "submitted"

    results = {}
    render(root, root / "dashboard.html")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, path, row) for path, row in zip(sources, cases)]
        for future in as_completed(futures):
            qid, status = future.result()
            results[qid] = status
            print(f"Progress {len(results)}/{count}: {qid} ({status})", flush=True)
            render(root, root / "dashboard.html")
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--catalog", type=Path, default=CATALOG)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--entrant", default="deepseek-codex")
    p.add_argument("--model", default="deepseek-v4-pro")
    p.add_argument("--harness", choices=sorted(AGENTS), default="codex")
    p.add_argument("--search-provider", choices=sorted(CREDENTIALS), default="deepseek")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--fixture", action="store_true")
    a = p.parse_args()
    result = execute(a.store.resolve(), a.catalog.resolve(), a.count, a.entrant,
                     a.model, a.harness, a.search_provider, a.workers, a.fixture)
    print(json.dumps(result, indent=2))
    return int(any(status != "submitted" for status in result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
