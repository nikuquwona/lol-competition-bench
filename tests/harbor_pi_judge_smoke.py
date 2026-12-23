"""Real Pi + Docker, offline model fixture. Run with .venv/bin on PATH and PYTHONPATH=."""
import json
from pathlib import Path
import shlex
import tempfile
from unittest.mock import patch

from forecasting.core import load, write_once
from forecasting.offline import jobs, pi_judge, review
from forecasting.offline.dataset import DEFAULT, freeze
from forecasting.offline.report import report

CASE = "w2025-sf1-gen-kt-series"
MODEL = "openrouter/z-ai/glm-5.3:free"
# Fail if the CLI cannot read the full snapshot or can access privileged files.
COMMAND = """from pathlib import Path
import json
p = Path('/evidence')
assert set(f.name for f in p.iterdir()) == {'games.jsonl','README.md','instruction.md','brief.md','prediction.json','question.json','regional.jsonl','ranked.jsonl','patch.json'}
assert json.loads((p/'patch.json').read_text())['patch']=='15.20' and (p/'regional.jsonl').stat().st_size
assert not Path('/private-wire').exists() and not Path('/run/bench-secrets').exists()
brief = (p/'brief.md').read_text()
assert json.loads((p/'prediction.json').read_text())['probabilities']
games = [json.loads(s) for s in (p/'games.jsonl').read_text().splitlines()]
assert len(games) == 152 and sum(g['patch']=='15.20' for g in games) == 72
print('verified 152 games, 72 on patch 15.20')
votes = {f'c{i}': dict(score='yes' if i%2 == 0 else 'no', quote=brief[:18], reasoning='模拟判定，仅验证隔离和轨迹。') for i in range(5)}
Path('/app/grade.json').write_text(json.dumps(votes))
"""


def smoke(root):
    manifest = freeze(DEFAULT.parent / "worlds-classics", root, "oracle", None)
    write_once(root / "manifest.json", manifest)
    for key in manifest["items"]:
        trial = root / "jobs/forecast" / key
        write_once(trial / "result.json", dict(task_name=key, started_at="2026-11-03T00:00:00Z",
                                               finished_at="2026-11-03T01:00:00Z"))
        opts = load(root / "frozen" / key / "question.json")["options"]
        app = trial / "artifacts/app"
        write_once(app / "prediction.json", {"probabilities": dict.fromkeys(opts, 1 / len(opts))})
        if (root / "frozen" / key / "rubric.json").exists():
            (app / "brief.md").write_text("模拟简报，筛选本届瑞士轮全部小局，供本地工具读取。")
    jobs.seal(root)
    build = pi_judge.build_task

    def fake_task(task, *args):
        build(task, *args)
        compose = task / "environment/docker-compose.yaml"
        spec = load(compose)
        gateway = spec["services"]["gateway"]
        assert gateway["network_mode"] == "none"
        gateway["environment"]["BENCH_FIXTURE_COMMAND"] = (
            "test ! -w /evidence/games.jsonl && python3 -c " + shlex.quote(COMMAND))
        compose.write_text(json.dumps(spec))

    with patch.object(pi_judge, "route", return_value=("fixture", pi_judge.route(MODEL)[1])), \
         patch.object(pi_judge, "build_task", side_effect=fake_task):
        review.review(root, MODEL, case=CASE, workers=3)
        with patch.object(jobs, "run_native", side_effect=AssertionError("Duplicate judge run")):
            review.review(root, MODEL, case=CASE)
    folder = root / "reviews-pi" / CASE
    assert load(folder / "result.json")["points"] == [20, 0, 20, 0, 20]
    calls = [load(folder / f"sample-{i}.json")["call"] for i in range(3)]
    assert len({c["session"] for c in calls}) == 3 and all(c["calls"] >= 2 for c in calls)
    report(root)
    replay = (root / "Judge.html").read_text()
    assert "verified 152 games, 72 on patch 15.20" in replay
    assert load(folder / "result.json")["simulated"]
    print("Three isolated Pi judgments verified", [c["calls"] for c in calls])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="lol-pi-judge-") as tmp:
        smoke(Path(tmp))
