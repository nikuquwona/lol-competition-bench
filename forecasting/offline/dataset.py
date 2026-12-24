"""Freeze a versioned, answer-free task set. Outcomes are read only at settlement."""
import hashlib
import json
from pathlib import Path
import shutil

from forecasting.core import ID, load, question, stamp, write_once
from forecasting.native import configure_native, ROOT
from forecasting.offline.evidence import (
    PUBLIC_EXTRAS, SUPPLEMENTS, read_snapshot, read_log, read_supplements,
    select_games, strip_calendar, write_games, write_supplements,
)
from forecasting.offline.scoring import market, read_submission


DEFAULT = ROOT / "datasets/offline/worlds-2026"
POLICY = {"lambda": 0.5, "epsilon": 1e-6}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder):
    return {str(p.relative_to(folder)): digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def public_question(q):
    return dict(question=strip_calendar(q["question"]), options=q["options"],
                resolution_rule=strip_calendar(q["resolution_rule"]))


def instruction(q, brief, context="", *, supplements=False):
    visible = public_question(q)
    guide = ("资料位于只读目录 `/evidence/`。请查看 `README.md`，可自行查阅国际赛、赛区联赛、选手排位样本和版本改动。"
             if supplements else "请以 `/evidence/games.jsonl` 中的对局和 `/evidence/README.md` 中的说明为依据。")
    text = f"""# 英雄联盟职业赛事预测

{visible['question']}

{visible['resolution_rule']}
{context}

## 对局资料

{guide}
具体赛事事实只取自提供的材料。可以运用游戏知识解释数据，也可以用 Python 或 shell 分析。

## 提交

将概率分布写入 `/app/prediction.json`。顶层只含 `probabilities`，键与 `/evidence/question.json` 的 `options` 一致，每项为 0 到 1 的数字，总和为 1。
"""
    if brief is True:
        text += """
请在 `/app/brief.md` 写一份给解说团队的简短分析，说明你为什么给出这个概率。角度和写法自选，让读者能在材料中核对关键依据即可。
"""
    elif brief:
        text += f"""
## 解说短评

{brief}

写入 `/app/brief.md`，引用至少两条相关小局的完整 `id`。说明可复算的依据、概率理由，以及可能改变判断的反证或条件。请区分小局与系列赛。
"""
    return text


CONFIG = """schema_version = "1.4"
artifacts = {artifacts}

[environment]
network_mode = "no-network"

[agent]
timeout_sec = 3600
user = "agent"

[verifier]
environment_mode = "separate"
timeout_sec = 30

[verifier.environment]
network_mode = "no-network"
"""
AGENT_IMAGE = """FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tmux asciinema && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home agent && mkdir -p /app && chown agent:agent /app
WORKDIR /app
COPY data/ /evidence/
RUN chmod -R a-w /evidence
"""


def stage_task(task, bundle, artifacts, *, metadata=None, submission=None):
    """Only whitelisted evidence enters the image. Judges also see the anonymous answer."""
    q = load(bundle / "question.json")
    data = task / "environment/data"
    data.mkdir(parents=True)
    config = CONFIG.format(artifacts=json.dumps(artifacts))
    if metadata:
        config += "\n[metadata]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in metadata.items())
    (task / "task.toml").write_text(config)
    for name in ("games.jsonl", "README.md", *PUBLIC_EXTRAS):
        if name in PUBLIC_EXTRAS and not (bundle / name).exists():
            continue
        shutil.copyfile(bundle / name, data / name)
    write_once(data / "question.json", public_question(q))
    if submission:
        shutil.copyfile(bundle / "instruction.md", data / "instruction.md")
        shutil.copyfile(submission / "brief.md", data / "brief.md")
        write_once(data / "prediction.json", read_submission(submission / "prediction.json", q))
    # Docker copies host modes. Keep the public pack readable even under umask 077.
    data.chmod(0o755)
    for path in data.iterdir():
        path.chmod(0o644)
    return q


def build_task(task, bundle, *, harness="oracle", model=None, settlement=None):
    """The agent build context is an allowlist. The verifier never boots the relay."""
    brief = (bundle / "rubric.json").exists()
    artifacts = ["/app/prediction.json"] + (["/app/brief.md"] if brief else [])
    q = stage_task(task, bundle, artifacts, metadata=load(bundle / "metadata.json"))
    env = task / "environment"
    tests = task / "tests"
    (task / "solution").mkdir()
    shutil.copyfile(bundle / "instruction.md", task / "instruction.md")
    # The verifier alone needs the stable ID and cutoff for settlement and reference checks.
    write_once(tests / "question.json", {k: q[k] for k in ("id", "as_of", "options")})
    if harness == "oracle":
        (env / "Dockerfile").write_text(AGENT_IMAGE)
        (env / "docker-compose.yaml").write_text("services:\n  main:\n    network_mode: none\n")
    else:
        configure_native(q, task, harness, model)
    shutil.copyfile(Path(__file__).with_name("scoring.py"), tests / "scoring.py")
    write_once(tests / "settlement.json", settlement or dict(outcome=None, reference=None, **POLICY))
    (tests / "test.sh").write_text("#!/bin/sh\nset -eu\npython3 /tests/scoring.py\n")
    oracle = Path(__file__).with_name("oracle.sh").read_text()
    public = sorted(p.name for p in (env / "data").iterdir())
    (task / "solution/solve.sh").write_text(oracle.replace("NEEDS_BRIEF", str(brief)).replace("FILES", repr(public)))
    for f in [tests / "test.sh", task / "solution/solve.sh"]:
        f.chmod(0o755)


def freeze(source, root, harness, model):
    catalog = load(source / "catalog.json")
    dataset = catalog["dataset"]
    if not ID.fullmatch(dataset) or not catalog["tasks"] or type(catalog["reconstructed"]) is not bool:
        raise ValueError("Bad catalog")
    bank = source / "questions"
    games = source / "evidence/games.jsonl"
    if digest(games) != catalog["evidence_sha256"]:
        raise ValueError("Evidence digest changed")
    logs = extras = None
    if catalog.get("evidence_format") == "match-log-v1":
        if not catalog["reconstructed"]:
            raise ValueError("Match logs require a reconstructed release")
        logs = read_log(games, catalog["pools"])
        if "supplements" in catalog:
            if {f: digest(games.parent / f) for f in SUPPLEMENTS} != catalog["supplements"]:
                raise ValueError("Supplementary evidence digest changed")
            extras = read_supplements(games.parent, catalog["pools"])
    elif "evidence_format" in catalog:
        raise ValueError("Unknown evidence format")
    else:
        available, snapshot = read_snapshot(games)
    items = {}
    for item in catalog["tasks"]:
        slug = item["slug"]
        if not ID.fullmatch(slug):
            raise ValueError("Invalid question slug")
        q = question(load(bank / (slug + ".question.json")))
        key = q["id"]
        if key in items or q["dataset"] != dataset:
            raise ValueError("Duplicate or mismatched question")
        if not catalog["reconstructed"] and stamp(q["as_of"]) >= stamp(q["cutoff"]):
            raise ValueError("Expected a positive submission window")
        context, group = "", key
        if logs is not None:
            pool = item["pool"]
            group = f"{pool}-{item['series']}"
            rows, context = select_games(logs[pool], catalog["pools"][pool], item, q)
        else:
            if available > stamp(q["as_of"]):
                raise ValueError(f"Unavailable game at the cutoff for {key}")
            rows = snapshot
        bundle = root / "frozen" / key
        bundle.mkdir(parents=True, exist_ok=False)
        # Keep private metadata, labels, external links and other tasks out of the image.
        write_once(bundle / "question.json", {k: v for k, v in q.items() if k != "source"})
        write_once(bundle / "metadata.json", dict(domain=item["domain"], task_group=group,
                   phase=q["dimensions"]["phase"], category=q["category"], snapshot=catalog["snapshot"],
                   needs_brief=bool(item.get("brief"))))
        write_games(bundle, rows)
        if extras:
            write_supplements(bundle, extras, item, q, rows)
        shutil.copyfile(source / "evidence/README.md", bundle / "README.md")
        (bundle / "instruction.md").write_text(instruction(q, item.get("brief"), context, supplements=bool(extras)))
        if item.get("brief"):
            rubric = load(source / "private" / (slug + ".rubric.json"))
            rules = rubric["criteria"]
            if (rubric["id"] != key or not isinstance(rules, list) or len(rules) != 5
                    or not all(isinstance(r, str) and r.strip() for r in rules)
                    or len({r.strip() for r in rules}) != 5):
                raise ValueError(f"{key} needs five distinct, nonempty rubric criteria")
            write_once(bundle / "rubric.json", rubric)
        ref = source / "private" / (slug + ".reference.json")
        if ref.exists():
            reference = load(ref)
            market(q, reference)
            write_once(bundle / "reference.json", reference)
        task = root / "tasks" / key
        build_task(task, bundle, harness=harness, model=model)
        items[key] = dict(slug=slug, origin=q["source"], frozen=hashes(bundle), task=hashes(task))
    open_brief = {t["brief"] is True for t in catalog["tasks"] if t.get("brief")}
    if len(open_brief) > 1:
        raise ValueError("Do not mix open briefs with fixed citation requirements")
    return dict(dataset=dataset, snapshot=catalog["snapshot"], min_game_ids=0 if True in open_brief else 2,
                reconstructed=catalog["reconstructed"],
                policy=POLICY, harness=harness, model=model, items=items)
