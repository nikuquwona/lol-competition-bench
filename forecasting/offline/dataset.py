"""Freeze a versioned, answer-free task set. Outcomes are read only at settlement."""
import hashlib
import json
from pathlib import Path
import shutil

from forecasting.core import ID, load, question, stamp, write_once
from forecasting.native import configure_native, ROOT
from forecasting.offline.evidence import legacy_games, read_log, select_games, strip_calendar, write_games
from forecasting.offline.scoring import market
from production.build import CONFIG, AGENT_IMAGE

DEFAULT = ROOT / "datasets/offline/worlds-2026"
POLICY = {"lambda": 0.5, "epsilon": 1e-6}
FIELDS = set("series n patch bo series_time replay_published blue red blue_win blue_gd15 bp players id".split())
NESTED = {"bp": set("champion turn side action".split()), "players": set("role k champion d name side a".split())}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder):
    return {str(p.relative_to(folder)): digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def check_evidence(path, expected, cutoff):
    if digest(path) != expected:
        raise ValueError("Evidence digest changed")
    ids = set()
    for line in path.read_text().splitlines():
        g = json.loads(line)
        if (set(g) != FIELDS or g["id"] in ids or
                not stamp(g["series_time"]) < stamp(g["replay_published"]) <= cutoff or
                any(set(item) != keys for key, keys in NESTED.items() for item in g[key])):
            raise ValueError("Unexpected evidence fields, duplicate or unavailable game")
        ids.add(g["id"])
    if not ids:
        raise ValueError("No evidence")


def public_question(q):
    return dict(question=strip_calendar(q["question"]), options=q["options"],
                resolution_rule=strip_calendar(q["resolution_rule"]))


def instruction(q, brief, context=""):
    visible = public_question(q)
    text = f"""# 英雄联盟职业赛事预测

{visible['question']}

{visible['resolution_rule']}
{context}

## 对局资料

请以 `/evidence/games.jsonl` 中的对局和 `/evidence/README.md` 中的说明为依据，可用 Python 或 shell 自行分析。
具体赛事事实只取自提供的材料。可以运用游戏知识解释数据，信息不足时请体现不确定性。

## 提交

将概率分布写入 `/app/prediction.json`。顶层只含 `probabilities`，键与 `/evidence/question.json` 的 `options` 一致，每项为 0 到 1 的数字，总和为 1。
"""
    if brief:
        text += f"""
## 解说短评

{brief}

写入 `/app/brief.md`，引用至少两条相关小局的完整 `id`。说明可复算的依据、概率理由，以及可能改变判断的反证或条件。请区分小局与系列赛。
"""
    return text


def build_task(task, bundle, *, harness="oracle", model=None, settlement=None):
    """The agent build context is an allowlist. The verifier never boots the relay."""
    q = load(bundle / "question.json")
    brief = (bundle / "rubric.json").exists()
    env = task / "environment"
    tests = task / "tests"
    for folder in [env / "data", tests, task / "solution"]:
        folder.mkdir(parents=True, exist_ok=False)
    config = CONFIG.replace('"/app/prediction.json"]', '"/app/prediction.json", "/app/brief.md"]') if brief else CONFIG
    task_meta = load(bundle / "metadata.json")
    config += "\n[metadata]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in task_meta.items())
    (task / "task.toml").write_text(config)
    shutil.copyfile(bundle / "instruction.md", task / "instruction.md")
    for name in ["games.jsonl", "README.md"]:
        shutil.copyfile(bundle / name, env / "data" / name)
    write_once(env / "data/question.json", public_question(q))
    # Docker copies host modes, including a restrictive launcher umask. The
    # unprivileged analyst must be able to traverse and read the public pack.
    (env / "data").chmod(0o755)
    for path in (env / "data").iterdir():
        path.chmod(0o644)
    # The verifier alone needs the stable ID and cutoff for settlement and reference checks.
    write_once(tests / "question.json", {k: q[k] for k in ("id", "as_of", "options")})
    if harness == "oracle":
        image = AGENT_IMAGE.replace("COPY snapshot.json /app/snapshot.json", "COPY data/ /evidence/\nRUN chmod -R a-w /evidence")
        (env / "Dockerfile").write_text(image)
        (env / "docker-compose.yaml").write_text("services:\n  main:\n    network_mode: none\n")
    else:
        configure_native(q, task, harness, model, "offline", "live")
    for script in (Path(__file__).with_name("scoring.py"), ROOT / "forecasting/probability.py"):
        shutil.copyfile(script, tests / script.name)
    write_once(tests / "settlement.json", settlement or dict(outcome=None, reference=None, **POLICY))
    (tests / "test.sh").write_text("#!/bin/sh\nset -eu\npython3 /tests/scoring.py\n")
    oracle = Path(__file__).with_name("oracle.sh").read_text()
    (task / "solution/solve.sh").write_text(oracle.replace("NEEDS_BRIEF", str(brief)))
    for f in [tests / "test.sh", task / "solution/solve.sh"]:
        f.chmod(0o755)


def question_bank(source, dataset):
    # Local questions require the accompanying evidence and must stay out of online search batches.
    local = source / "questions"
    if local.is_dir():
        return local
    return source.parents[1] / "forecasting" / dataset


def freeze(source, root, harness, model):
    catalog = load(source / "catalog.json")
    dataset = catalog["dataset"]
    if not ID.fullmatch(dataset) or not catalog["tasks"] or type(catalog["reconstructed"]) is not bool:
        raise ValueError("Bad catalog")
    bank = question_bank(source, dataset)
    games = source / "evidence/games.jsonl"
    logs = None
    if catalog.get("evidence_format") == "match-log-v1":
        if not catalog["reconstructed"] or digest(games) != catalog["evidence_sha256"]:
            raise ValueError("Expected a pinned reconstructed match log")
        logs = read_log(games, catalog["pools"])
    elif "evidence_format" in catalog:
        raise ValueError("Unknown evidence format")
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
            check_evidence(games, catalog["evidence_sha256"], stamp(q["as_of"]))
            rows = legacy_games(games)
        bundle = root / "frozen" / key
        bundle.mkdir(parents=True, exist_ok=False)
        # Keep private metadata, labels, external links and other tasks out of the image.
        write_once(bundle / "question.json", {k: v for k, v in q.items() if k != "source"})
        write_once(bundle / "metadata.json", dict(domain=item["domain"], task_group=group,
                   phase=q["dimensions"]["phase"], category=q["category"], snapshot=catalog["snapshot"],
                   needs_brief=bool(item.get("brief"))))
        write_games(bundle, rows)
        shutil.copyfile(source / "evidence/README.md", bundle / "README.md")
        (bundle / "instruction.md").write_text(instruction(q, item.get("brief"), context))
        if item.get("brief"):
            rubric = load(source / "private" / (slug + ".rubric.json"))
            if rubric["id"] != key or len(rubric["criteria"]) != 5:
                raise ValueError("Missing or mismatched rubric")
            write_once(bundle / "rubric.json", rubric)
        ref = source / "private" / (slug + ".reference.json")
        if ref.exists():
            reference = load(ref)
            market(q, reference)
            write_once(bundle / "reference.json", reference)
        task = root / "tasks" / key
        build_task(task, bundle, harness=harness, model=model)
        items[key] = dict(slug=slug, origin=q["source"], frozen=hashes(bundle), task=hashes(task))
    return dict(dataset=dataset, snapshot=catalog["snapshot"], reconstructed=catalog["reconstructed"],
                policy=POLICY, harness=harness, model=model, items=items)
