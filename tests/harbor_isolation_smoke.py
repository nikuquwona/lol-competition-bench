"""Run two stages of one final concurrently. Requires Harbor and Docker, no API key.

Run with the venv active: PYTHONPATH=. python tests/harbor_isolation_smoke.py
"""
import base64
import json
from pathlib import Path
import tempfile
import uuid

from forecasting.core import load
from forecasting.native import AGENTS, adapter_args, configure_native
from forecasting.offline.dataset import DEFAULT, freeze, hashes
from forecasting.offline.jobs import harbor, trials


def main(root):
    model = "deepseek-flash"
    keys = ("w2025-f-kt-t1-series", "w2025-f-kt-t1-game3")
    markers = {key: uuid.uuid4().hex for key in keys}
    expected = {}
    freeze(DEFAULT.parent / "worlds-classics", root, "oracle", None)
    (root / "empty").mkdir()
    (root / "pair").mkdir()
    for key in keys:
        task = (root / "tasks" / key).rename(root / "pair" / key)
        expected[key] = hashes(task / "environment/data")
        assert set(expected[key]) == {"games.jsonl", "README.md", "question.json",
                                      "regional.jsonl", "ranked.jsonl", "patch.json"}
        (root / "wire" / key).mkdir(parents=True)
        with (task / "instruction.md").open("a") as prompt:
            prompt.write("\n" + markers[key] + "\n")
        q = load(root / "frozen" / key / "question.json")
        configure_native(q, task, "codex", model, "fixture")
        compose = task / "environment/docker-compose.yaml"
        spec = load(compose)
        # Let the real CLI report what it sees, independently of the fixture's prompt.
        env = spec["services"]["gateway"]["environment"]
        env["BENCH_FIXTURE_COMMAND"] = (
            "test ! -e /app/brief.md && test ! -e /private-wire && "
            "test ! -w /evidence/games.jsonl && "
            'cd /evidence && test "$(ls -A | wc -l)" -eq 6 && sha256sum * > /app/brief.md && '
            + env["BENCH_FIXTURE_COMMAND"]
        )
        compose.write_text(json.dumps(spec))

    assert len({files["games.jsonl"] for files in expected.values()}) == len(keys)
    harbor(["run", "-p", root / "pair", *adapter_args("codex", model),
            "--disable-verification", "-n", 2, "--jobs-dir", root / "jobs",
            "--job-name", "isolation", "--max-retries", 0],
           BENCH_SECRETS_DIR=str(root / "empty"), BENCH_WIRE_DIR=str(root / "wire"),
           **{AGENTS["codex"].credential: "bench-isolated"})
    records = trials(root / "jobs/isolation")
    assert set(records) == set(keys)
    for key, (trial, _) in records.items():
        app = trial / "artifacts/app"
        lines = (app / "brief.md").read_text().splitlines()
        assert {name: sha for sha, name in map(str.split, lines)} == expected[key]
        assert load(app / "prediction.json")["probabilities"] == {"KT Rolster": .5, "T1": .5}
        log = root / "wire" / key / "model-context.jsonl"
        requests = [e for e in map(json.loads, log.read_text().splitlines()) if e["type"] == "request"]
        assert len(requests) >= 2 and all(e["provider"] == "fixture" and not e["truncated"] for e in requests)
        context = b"".join(base64.b64decode(e["body_b64"]) for e in requests)
        assert {k for k, token in markers.items() if token.encode() in context} == {key}
        print(key, "isolated evidence and prompt verified")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="lol-isolation-") as tmp:
        main(Path(tmp))
