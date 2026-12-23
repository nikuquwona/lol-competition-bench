"""Use a single native Harbor job per entrant and preserve its original trials."""
import json
import math
import os
import uuid
from pathlib import Path
import subprocess
import tempfile

from forecasting.gateway.relay import MAX_CALLS
from forecasting.core import load, now, write_once, stamp, settle
from forecasting.native import AGENTS, adapter_args, ROOT
from forecasting.offline.dataset import freeze, build_task, hashes, digest
from forecasting.offline.scoring import read_submission, grade
from forecasting.offline.usage import measure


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
    run_native(root, args, harness, model, manifest["items"], "DEEPSEEK_API_KEY")


def run_native(root, args, harness, model, keys, secret_name):
    """Only the gateway service receives the selected upstream credential."""
    dummy_key = AGENTS[harness].credential
    for key in keys:
        (root / "wire" / key).mkdir(mode=0o700, parents=True)
    with tempfile.TemporaryDirectory(prefix="lol-offline-") as secrets:
        if secret_name:
            credential = Path(secrets) / secret_name
            credential.write_text(os.environ[secret_name])
            credential.chmod(0o600)
        harbor([*args, *adapter_args(harness, model)], BENCH_SECRETS_DIR=secrets, BENCH_WIRE_DIR=str(root / "wire"),
               **{dummy_key: "bench-isolated"})


def trials(job, *, record_failures=False):
    result = {}
    for path in job.glob("*/result.json"):
        data = load(path)
        key = data["task_name"]
        if key in result or (data.get("exception_info") and not record_failures) or not data.get("finished_at"):
            raise ValueError(f"Duplicate or failed trial for {key}. Inspect {path}")
        result[key] = (path.parent, data)
    return result


def verify_inputs(root):
    manifest = load(root / "manifest.json")
    for key, spec in manifest["items"].items():
        if hashes(root / "frozen" / key) != spec["frozen"] or hashes(root / "tasks" / key) != spec["task"]:
            raise ValueError(f"Frozen inputs changed for {key}")
    return manifest


def inference_calls(journal, model, *, failed, provider="deepseek"):
    if failed and not journal.exists():
        return 0
    requests, successes = set(), set()
    with journal.open() as events:
        for line in events:
            event = json.loads(line)
            if event.get("route") in ("/bench/fetch", "/bench/search"):
                raise ValueError("Online retrieval in offline run")
            if (event.get("type") == "request" and event.get("provider") == provider
                    and event.get("model") == model):
                requests.add(event["call_id"])
            if event.get("type") == "response" and event.get("status") == 200:
                successes.add(event["call_id"])
    if not failed and not requests.intersection(successes):
        raise ValueError("No successful inference")
    return len(requests)


def attest(root, key, path, harness, model, *, failed=False, provider="deepseek"):
    from harbor.models.trajectories import Trajectory
    agent = AGENTS[harness]
    calls = inference_calls(root / "wire" / key / "model-context.jsonl", model, failed=failed, provider=provider)
    folder = path / "agent"
    trace_path = folder / "trajectory.json"
    if harness in ("mcode", "dsh") and not trace_path.exists() and (folder / f"{harness}.jsonl").is_file():
        from forecasting.offline.trajectories import export_cli_trace
        instruction = (root / "frozen" / key / "instruction.md").read_text()
        try:
            export_cli_trace(folder, harness, agent.version, model, instruction)
        except ValueError:
            # A failed CLI may exit before the first complete JSONL event.
            if not failed:
                raise
    if failed and not trace_path.exists():
        return dict(calls=calls)
    trace = Trajectory.model_validate_json(trace_path.read_text())
    if trace.agent.name != agent.name or trace.agent.version != agent.version:
        raise ValueError("Wrong adapter identity")
    return dict(adapter=agent.name, version=agent.version, calls=calls, steps=len(trace.steps),
                atif_sha256=digest(trace_path))


def seal(root, *, record_failures=False):
    manifest = verify_inputs(root)
    job = root / "jobs/forecast"
    records = trials(job, record_failures=record_failures)
    if records.keys() != manifest["items"].keys():
        raise ValueError("Incomplete job. Check Harbor results before sealing.")
    receipts = {}
    for key, (path, data) in records.items():
        bundle = root / "frozen" / key
        q = load(bundle / "question.json")
        app = path / "artifacts/app"
        failure = (data.get("exception_info") or {}).get("exception_type")
        if not failure:
            try:
                read_submission(app / "prediction.json", q)
                if (bundle / "rubric.json").exists():
                    brief = app / "brief.md"
                    if brief.is_symlink() or not brief.is_file() or brief.stat().st_size > 65536 or not brief.read_text().strip():
                        raise ValueError(f"{key} missing a valid brief")
            except (ValueError, FileNotFoundError):
                if not record_failures:
                    raise
                failure = "InvalidSubmission"
        harness = manifest["harness"]
        info = {}
        if harness != "oracle":
            info = attest(root, key, path, harness, manifest["model"], failed=bool(failure))
            info["usage"] = measure(root / "wire" / key / "model-context.jsonl")
        if failure:
            info["failure"] = failure
            message = (data.get("exception_info") or {}).get("exception_message") or ""
            if info.get("calls") == MAX_CALLS and "429" in message:
                info["call_limit"] = MAX_CALLS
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
    bank = source / "questions"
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
    source_job = root / "jobs/forecast"
    eligible = {key for key, row in receipts.items() if not row.get("failure")}
    if not eligible:
        return
    if len(eligible) < len(receipts):
        # A Harbor regrade enumerates every trial in the input job. Expose only
        # finished submissions without changing the original trial directories.
        subset = root / "regrade-inputs" / tag
        subset.mkdir(parents=True)
        for name in ["config.json", *(receipts[key]["trial"] for key in eligible)]:
            (subset / name).symlink_to((source_job / name).resolve())
        source_job = subset
    harbor(["job", "regrade", source_job, "-p", tasks, "--job-name", tag,
            "-o", root / "jobs", "-n", workers])
    rows = trials(root / "jobs" / tag)
    if rows.keys() != eligible:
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
