"""Freeze a versioned, answer-free task set. Outcomes are read only at settlement."""
import hashlib
import json
from pathlib import Path
import shutil

from forecasting.core import ID, load, question, stamp, write_once
from forecasting.native import configure_native, ROOT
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


def instruction(q, brief):
    text = f"""# {q['event']}

你是英雄联盟职业赛事分析师。信息时点为 {q['as_of']}，预测截止为 {q['cutoff']}。
{q['question']}
结算规则为 {q['resolution_rule']}

只用 /evidence/question.json 的题目与选项、/evidence/games.jsonl 的历史对局、/evidence/README.md 的字段说明和当时可得的领域知识。
可以用 Python 或 shell 自主分析。禁止联网、使用赔率或预测市场信息、引用未来信息。资料不全时反映不确定性。
请将概率分布写入 /app/prediction.json，顶层只含 probabilities，以 options 中的全部队名为键，值为 0 到 1 的数字，总和为 1。
"""
    if brief:
        text += f"""
## 解说席赛前短评

{brief}
请写入 /app/brief.md，简明说明可复算的依据、为何给出该胜率以及可能改变判断的反证或条件。
引用至少两条相关历史对局的完整 id，区分小局和系列赛。允许不同判断和方法。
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
    for name in ["games.jsonl", "README.md", "question.json"]:
        shutil.copyfile(bundle / name, env / "data" / name)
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


def freeze(source, root, harness, model):
    catalog = load(source / "catalog.json")
    dataset = catalog["dataset"]
    if not ID.fullmatch(dataset) or not catalog["tasks"] or type(catalog["reconstructed"]) is not bool:
        raise ValueError("Bad catalog")
    bank = source.parents[1] / "forecasting" / dataset
    games = source / "evidence/games.jsonl"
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
        check_evidence(games, catalog["evidence_sha256"], stamp(q["as_of"]))
        bundle = root / "frozen" / key
        bundle.mkdir(parents=True, exist_ok=False)
        # Keep private metadata, labels, external links and other tasks out of the image.
        write_once(bundle / "question.json", {k: v for k, v in q.items() if k != "source"})
        write_once(bundle / "metadata.json", dict(domain=item["domain"], task_group=key,
                   phase=q["dimensions"]["phase"], category=q["category"], snapshot=catalog["snapshot"],
                   needs_brief=bool(item.get("brief"))))
        for file in ["games.jsonl", "README.md"]:
            shutil.copyfile(source / "evidence" / file, bundle / file)
        (bundle / "instruction.md").write_text(instruction(q, item.get("brief")))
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
