"""Use a single native Harbor job per entrant and preserve its original trials."""
import json
import math
import os
import uuid
from pathlib import Path
import subprocess
import tempfile

from forecasting.cli import now
from forecasting.core import load, write_once, stamp, settle
from forecasting.native import AGENTS, adapter_args, ROOT
from forecasting.offline.dataset import freeze, build_task, hashes, digest, question_bank
from forecasting.offline.scoring import read_submission, grade


def harbor(args, **extra):
    # Harbor snapshots its configuration. Never pass the upstream credential to it.
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_TOKEN", "_AUTH_TOKEN"))}
    env.update(extra, PYTHONPATH=str(ROOT))
    subprocess.run(["harbor", *map(str, args)], env=env, check=True)


def launch(source, root, harness, model, workers):
    if harness != "oracle" and not os.environ.get("DEEPSEEK_API_KEY"):
        raise ValueError("Set DEEPSEEK_API_KEY for a native run")
    if harness == "oracle":
        model = None
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest = freeze(source, root, harness, model)
    manifest["frozen_at"] = now()
    write_once(root / "manifest.json", manifest)
    args = ["run", "-p", root / "tasks", "--disable-verification", "-n", workers,
            "-o", root / "jobs", "--job-name", "forecast", "--max-retries", 0]
    if harness == "oracle":
        harbor([*args, "-a", "oracle"])
        return
    dummy_key = AGENTS[harness][-1]
    args += adapter_args(harness, model)
    for key in manifest["items"]:
        (root / "wire" / key).mkdir(mode=0o700, parents=True)
    with tempfile.TemporaryDirectory(prefix="lol-offline-") as secrets:
        credential = Path(secrets) / "DEEPSEEK_API_KEY"
        credential.write_text(os.environ["DEEPSEEK_API_KEY"])
        credential.chmod(0o600)
        harbor(args, BENCH_SECRETS_DIR=secrets, BENCH_WIRE_DIR=str(root / "wire"),
               **{dummy_key: "bench-isolated"})


def trials(job):
    result = {}
    for path in job.glob("*/result.json"):
        data = load(path)
        key = data["task_name"]
        if key in result or data.get("exception_info") or not data.get("finished_at"):
            raise ValueError(f"Duplicate or failed trial for {key}. Inspect {path}")
        result[key] = (path.parent, data)
    return result


def verify_inputs(root):
    manifest = load(root / "manifest.json")
    for key, spec in manifest["items"].items():
        if hashes(root / "frozen" / key) != spec["frozen"] or hashes(root / "tasks" / key) != spec["task"]:
            raise ValueError(f"Frozen inputs changed for {key}")
    return manifest


def attest(root, key, path, harness, model):
    from harbor.models.trajectories import Trajectory
    trace = Trajectory.model_validate_json((path / "agent/trajectory.json").read_text())
    agent, _, version, _, _ = AGENTS[harness]
    if trace.agent.name != agent or trace.agent.version != version:
        raise ValueError("Wrong adapter identity")
    events = [json.loads(line) for line in (root / "wire" / key / "model-context.jsonl").read_text().splitlines()]
    requests = {e["call_id"] for e in events if e.get("type") == "request" and e.get("provider") == "deepseek" and e.get("model") == model}
    if any(e.get("route") in ("/bench/fetch", "/bench/search") for e in events):
        raise ValueError("Online retrieval in offline run")
    if not any(e.get("type") == "response" and e.get("call_id") in requests and e.get("status") == 200 for e in events):
        raise ValueError("No successful inference")
    return dict(adapter=agent, version=version, calls=len(requests), steps=len(trace.steps),
                atif_sha256=digest(path / "agent/trajectory.json"))


def seal(root):
    manifest = verify_inputs(root)
    job = root / "jobs/forecast"
    records = trials(job)
    if records.keys() != manifest["items"].keys():
        raise ValueError("Incomplete job. Check Harbor results before sealing.")
    receipts = {}
    for key, (path, data) in records.items():
        bundle = root / "frozen" / key
        q = load(bundle / "question.json")
        app = path / "artifacts/app"
        read_submission(app / "prediction.json", q)
        if (bundle / "rubric.json").exists():
            brief = app / "brief.md"
            if brief.is_symlink() or not brief.is_file() or brief.stat().st_size > 65536 or not brief.read_text().strip():
                raise ValueError(f"{key} missing a valid brief")
        native = manifest["harness"] != "oracle"
        info = attest(root, key, path, manifest["harness"], manifest["model"]) if native else {}
        end = stamp(data["finished_at"])
        before = stamp(q["as_of"]) <= stamp(data["started_at"]) <= end < stamp(q["cutoff"])
        receipts[key] = dict(trial=path.name, submitted_at=data["finished_at"], before_cutoff=before,
                             artifacts=hashes(path / "artifacts"), **info)
    write_once(root / "receipts.json", dict(manifest=digest(root / "manifest.json"), items=receipts, sealed_at=now()))


def sealed(root):
    manifest = verify_inputs(root)
    receipts = load(root / "receipts.json")
    if receipts["manifest"] != digest(root / "manifest.json") or receipts["items"].keys() != manifest["items"].keys():
        raise ValueError("Manifest mismatch")
    for key, receipt in receipts["items"].items():
        path = root / "jobs/forecast" / receipt["trial"]
        if hashes(path / "artifacts") != receipt["artifacts"]:
            raise ValueError(f"Changed submission for {key}")
        if "atif_sha256" in receipt and digest(path / "agent/trajectory.json") != receipt["atif_sha256"]:
            raise ValueError(f"Changed trajectory for {key}")
    return manifest, receipts["items"]


def regrade(root, source, workers):
    """Settle only from sealed artifacts, including when only some outcomes exist."""
    manifest, receipts = sealed(root)
    bank = question_bank(source, manifest["dataset"])
    settings = {}
    for key, item in manifest["items"].items():
        bundle = root / "frozen" / key
        q = load(bundle / "question.json")
        incoming = bank / (item["slug"] + ".outcome.json")
        recorded = root / "outcomes" / (key + ".json")
        if incoming.exists():
            outcome = settle(q, load(incoming))
            if not recorded.exists():
                write_once(recorded, outcome)
            elif load(recorded) != outcome:
                raise ValueError(f"Cannot silently replace settled outcome for {key}")
        ref = bundle / "reference.json"
        settings[key] = dict(outcome=load(recorded) if recorded.exists() else None,
                             reference=load(ref) if ref.exists() else None, **manifest["policy"])
    ready = sum(x["outcome"] is not None for x in settings.values())
    if not ready:
        return
    report = root / "scores" / f"{ready}.json"
    if report.exists():
        return
    # A failed regrade can be retried without overwriting its artifacts.
    tag = f"grade-{ready}-{uuid.uuid4().hex[:8]}"
    tasks = root / "verifiers" / tag
    for key, config in settings.items():
        build_task(tasks / key, root / "frozen" / key, settlement=config)
    harbor(["job", "regrade", root / "jobs/forecast", "-p", tasks, "--job-name", tag,
            "-o", root / "jobs", "-n", workers])
    rows = trials(root / "jobs" / tag)
    if rows.keys() != settings.keys():
        raise ValueError("Incomplete regrade")
    sealed(root)
    scores = {}
    for key, (path, data) in rows.items():
        q = load(root / "frozen" / key / "question.json")
        original = root / "jobs/forecast" / receipts[key]["trial"] / "artifacts/app"
        submission = read_submission(original / "prediction.json", q)
        reward = data["verifier_result"]["rewards"]
        if hashes(original) != hashes(path / "artifacts/app"):
            raise ValueError(f"Regrade changed submitted files for {key}")
        expected = grade(q, submission, settings[key])
        if reward.keys() != expected.keys() or not all(
                math.isclose(reward[k], v, rel_tol=1e-12, abs_tol=1e-12) for k, v in expected.items()):
            raise ValueError(f"Verifier disagrees with sealed submission for {key}")
        scores[key] = dict(rewards=reward, trial=path.name, outcome=settings[key]["outcome"])
    write_once(report, dict(job=tag, receipts=digest(root / "receipts.json"), items=scores))
