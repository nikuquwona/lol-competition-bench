"""Harbor host adapter. Only the cut-off snapshot and task instruction cross into the CLI worker."""

import asyncio
import json
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path

from harbor.agents.base import BaseAgent
from evaluation.cli.client import BIN
from evaluation.cli.wire import FILENAME, create_private_file


class CompetitionCLI(BaseAgent):
    @staticmethod
    def name():
        return "lol-competition-cli"

    def version(self):
        return "1"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        name = os.environ["BENCH_CLI"]
        if name not in BIN:
            raise ValueError("Unsupported CLI")
        mode = os.environ["BENCH_MODE"]
        if mode not in ("live", "openrouter-free", "vendor", "fixture"):
            raise ValueError("Unsupported trial mode")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            await environment.download_file(
                "/app/snapshot.json", root / "snapshot.json"
            )
            (root / "instruction.md").write_text(instruction)
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "evaluation.cli.worker",
                name,
                os.environ["BENCH_MODEL"],
                mode,
                str(root / "snapshot.json"),
                str(root / "instruction.md"),
                str(root / "out"),
            )
            try:
                if await proc.wait():
                    raise RuntimeError(
                        f"{name} worker failed; do not count as a valid forecast"
                    )
            finally:
                if proc.returncode is None:
                    proc.send_signal(signal.SIGTERM)
                    await proc.wait()
                self.logs_dir.mkdir(parents=True, exist_ok=True)
                for filename in ("cli-events.log", "stderr.txt"):
                    captured = root / "out" / filename
                    if captured.is_file():
                        shutil.copyfile(captured, self.logs_dir / filename)
                wire = root / "out" / FILENAME
                if wire.is_file():
                    # Organizer-only Harbor agent logs, including failed trials.
                    target = self.logs_dir / FILENAME
                    create_private_file(target)
                    shutil.copyfile(wire, target)
            runtime_path = root / "out/run.json"
            self.logs_dir.joinpath("cli-run.json").write_bytes(runtime_path.read_bytes())
            if json.loads((root / "snapshot.json").read_text()).get("forecast_question"):
                from forecasting.trajectory import write_atif
                try:
                    write_atif(self.logs_dir / "cli-events.log", instruction,
                               json.loads(runtime_path.read_text()),
                               str(self.session_id or self.logs_dir.name),
                               self.logs_dir / "trajectory.json")
                except Exception as exc:
                    # Raw logs are authoritative, and a conversion failure must not erase a prediction.
                    (self.logs_dir / "trajectory-error.txt").write_text(type(exc).__name__ + "\n")
            await environment.upload_file(
                root / "out/prediction.json", "/app/prediction.json"
            )
