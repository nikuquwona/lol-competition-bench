"""Blind grading rules. Pi runs three independent trials per brief."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import uuid

from forecasting.core import load, write_once
from forecasting.native import AGENTS
from forecasting.offline import jobs, pi_judge
from forecasting.offline.dataset import digest

SAMPLES = 3


@dataclass
class Submission:
    bundle: Path
    app: Path
    brief: str
    rules: list[str]
    citations: list[str]
    count: int


def references(bundle, brief):
    games = [json.loads(line) for line in (bundle / "games.jsonl").read_text().splitlines()]
    # Avoid counting a shorter ID inside a longer citation (e.g. G1 in G10).
    tokens = set(re.findall(r"[A-Za-z0-9_-]+", brief))
    citations = [g["id"] for g in games if g["id"] in tokens]
    for name in ("regional.jsonl", "ranked.jsonl"):
        if (bundle / name).is_file():
            rows = (json.loads(line) for line in (bundle / name).read_text().splitlines())
            citations.extend(row["id"] for row in rows if row["id"] in tokens)
    return games, citations


def aggregate(samples, valid_citations, min_game_ids=2):
    if len(samples) != SAMPLES or any(len(row) != 5 for row in samples):
        raise ValueError("Incomplete review")
    points = []
    for votes in zip(*samples):
        values = [v["pass_check"] for v in votes]
        if not all(type(v) is int and v in {0, 1} for v in values):
            raise ValueError("Invalid vote")
        points.append(20 if sum(values) > SAMPLES // 2 else 0)
    if len(valid_citations) < min_game_ids:
        points[0] = 0
    return points


def publish(directory, model, samples, rules, citations, *, min_game_ids=2, **metadata):
    points = aggregate(samples, citations, min_game_ids)
    write_once(directory / "result.json", dict(model=model, calibrated=False, points=points,
               rubric=sum(points), citations=citations, min_game_ids=min_game_ids, criteria=rules, samples=samples, **metadata))


def review(root, judge, *, case=None, workers=1):
    manifest, receipts = jobs.sealed(root)
    mode, model = pi_judge.route(judge)
    target = root / "reviews-pi"
    policy = target / "policy.json"
    minimum = manifest.get("min_game_ids", 2)
    template = pi_judge.OPEN_PROMPT if minimum == 0 else pi_judge.PROMPT
    spec = dict(harness="pi", version=AGENTS["pi"].version, judge=judge, samples=SAMPLES,
                prompt=template, receipts=digest(root / "receipts.json"), simulated=mode == "fixture")
    if policy.exists() and load(policy) != spec:
        raise ValueError("Cannot mix Pi judge policies or submissions")
    selected = [k for k in manifest["items"] if not receipts[k].get("failure")
                and (case is None or k == case) and (root / "frozen" / k / "rubric.json").is_file()]
    if case is not None and not selected:
        raise ValueError("Unknown question, failed submission or no brief required")
    batch = target / "runs" / uuid.uuid4().hex
    pending, inputs = {}, {}
    for key in selected:
        folder = target / key
        if (folder / "result.json").exists():
            continue
        app = root / "jobs/forecast" / receipts[key]["trial"] / "artifacts/app"
        bundle = root / "frozen" / key
        rules = load(bundle / "rubric.json")["criteria"]
        brief = (app / "brief.md").read_text()
        games, citations = references(bundle, brief)
        inputs[key] = Submission(bundle, app, brief, rules, citations, len(games))
        for i in range(SAMPLES):
            sample = folder / f"sample-{i}.json"
            if not sample.exists():
                pending[f"vote-{len(pending):04}"] = (key, sample)

    errors = []
    if pending:
        secret = pi_judge.required_key(mode)
        if not policy.exists():
            write_once(policy, spec)
        for name, (key, _) in pending.items():
            sub = inputs[key]
            prompt = pi_judge.instruction(sub.rules, sub.count, template)
            pi_judge.build_task(batch / "tasks" / name, sub.bundle, sub.app, prompt, model, mode)
        write_once(batch / "index.json", {n: [k, path.name] for n, (k, path) in pending.items()})
        args = ["run", "-p", batch / "tasks", "--disable-verification", "--max-retries", 0,
                "-n", 1 if mode == "openrouter-free" else workers, "-o", batch / "jobs", "--job-name", "judge"]
        try:
            jobs.run_native(batch, args, "pi", model, pending, secret)
        except subprocess.CalledProcessError:
            # Preserve valid sibling trials even if Harbor exits nonzero.
            if not any((batch / "jobs/judge").glob("*/result.json")):
                raise
        jobs.sealed(root)
        records = jobs.trials(batch / "jobs/judge", record_failures=True)
        provider = {"openrouter-free": "openrouter", "live": "deepseek", "fixture": "fixture"}[mode]
        for name, (key, sample) in pending.items():
            try:
                if name not in records:
                    raise ValueError("No trial result")
                vote = pi_judge.collect_vote(batch, name, *records[name], inputs[key].brief, model, provider)
                write_once(sample, vote)
            except (OSError, ValueError) as exc:
                errors.append(f"{key}/{sample.name}: {exc}")

    for key, sub in inputs.items():
        folder = target / key
        files = [folder / f"sample-{i}.json" for i in range(SAMPLES)]
        if not all(f.is_file() for f in files):
            continue
        samples = [load(f) for f in files]
        if len({s["call"]["session"] for s in samples}) != SAMPLES:
            raise ValueError("Expected a distinct Pi session for each vote")
        for sample in samples:
            trial = pi_judge.checked_trial(folder, sample)
            if pi_judge.parse_grade(trial / "artifacts/app/grade.json", sub.brief) != sample["votes"]:
                raise ValueError("Saved votes disagree with submitted Pi grade")
        publish(folder, judge, [s["votes"] for s in samples], sub.rules, sub.citations,
                harness="pi", version=AGENTS["pi"].version, games=sub.count, simulated=spec["simulated"],
                min_game_ids=minimum)
    if errors:
        raise ValueError(f"{len(errors)} Pi votes pending. Rerun review to resume. " + errors[0])
