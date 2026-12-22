"""Harbor's installed adapters with an isolated task-local MCP and model relay."""
import json
from datetime import timezone
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from forecasting.core import compile_task, stamp
from evaluation.cli.search import CREDENTIALS

ROOT = Path(__file__).resolve().parents[1]

# Explicit native capability/versions; opaque vendor search is not a controlled track.
AGENTS = {
    "codex": ("codex", "@openai/codex", "0.167.0", "openai", "OPENAI_API_KEY"),
    "claude": ("claude-code", "@anthropic-ai/claude-code", "2.1.319", "anthropic", "ANTHROPIC_API_KEY"),
    "pi": ("pi", "@earendil-works/pi-coding-agent", "0.85.1", "openai", "OPENAI_API_KEY"),
    "kimi": ("kimi-code", "@moonshot-ai/kimi-code", "2.5.2", "openai", "KIMI_MODEL_API_KEY"),
    "mcode": ("mcode", "@minimax-ai/code", "0.9.2", "openai", "OPENAI_API_KEY"),
    "dsh": ("dsh", "@deepseek-ai/dsh", "0.3.0-rc.4", "anthropic", "ANTHROPIC_API_KEY"),
}

ONLINE_AGENTS = {k: v for k, v in AGENTS.items() if k not in {"mcode", "dsh"}}

PREINSTALLED_ADAPTERS = {
    "pi": "forecasting.preinstalled:PreinstalledPi",
    "kimi": "forecasting.preinstalled:PreinstalledKimi",
    "mcode": "forecasting.preinstalled:PreinstalledMCode",
    "dsh": "forecasting.preinstalled:DeepSeekHarness",
}

ENTRYPOINT = """#!/bin/sh
set -eu
socat TCP4-LISTEN:8787,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/relay/inference &
exec "$@"
"""

GATEWAY_BOOT = """import json, os, sys
from pathlib import Path
secrets = Path('/run/bench-secrets')
for name in secrets.iterdir():
    os.environ[name.name] = name.read_text()
os.execv(sys.executable, [sys.executable, '/opt/gateway.py', *sys.argv[1:]])
"""


def prepare(q, root, harness, model, provider, mode):
    if harness not in ONLINE_AGENTS:
        raise ValueError("This adapter is only supported with offline evidence")
    task = root / q["id"]
    compile_task(q, task)
    configure_native(q, task, harness, model, provider, mode)
    return task


def configure_native(q, task, harness, model, provider, mode):
    """Share the pinned adapter and isolated model relay across evidence protocols."""
    offline = provider == "offline"
    env = task / "environment"
    agent, package, version, _, _ = AGENTS[harness]
    (env / "Dockerfile").write_text(
        "FROM node:24-bookworm-slim\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv socat curl git ripgrep tmux asciinema sudo && rm -rf /var/lib/apt/lists/*\n"
        f"RUN npm install -g {package}@{version}\n"
        + ("RUN npm install --prefix /tmp/harbor-pi-mcp-adapter --ignore-scripts pi-mcp-adapter@2.34.0\n" if harness == "pi" else "")
        + ("" if offline else "RUN python3 -m venv /opt/bench-mcp && /opt/bench-mcp/bin/pip install --no-cache-dir mcp==1.26.0\n"
           "COPY mcp_bridge.py /opt/bench/mcp_bridge.py\n")
        + "RUN useradd --create-home --shell /bin/bash agent && mkdir -p /app /opt/bench && chown agent:agent /app\n"
        + ("RUN mkdir -p /home/agent/.nvm && echo 'export PATH=/usr/local/bin:$PATH' > /home/agent/.nvm/nvm.sh\n" if harness == "mcode" else "")
        + "COPY relay.sh /opt/bench/relay.sh\n"
        "RUN chmod +x /opt/bench/relay.sh\n"
        "WORKDIR /app\n"
        "RUN arch=$(dpkg --print-architecture) && curl -fsSL --retry 3 --max-time 30 https://deb.debian.org/debian/pool/main/f/faketime/libfaketime_0.9.10-2.1_${arch}.deb -o /tmp/libfaketime.deb && dpkg -i /tmp/libfaketime.deb && rm /tmp/libfaketime.deb && ln -s \"$(find /usr/lib -name libfaketime.so.1 -print -quit)\" /opt/bench/libfaketime.so.1\n"
        # Claude's launcher may inherit a stale libfaketime shared-memory handle.
        # Reset only that handle; the native binary, adapter and clock policy stay unchanged.
        + ("RUN mv /usr/local/bin/claude /usr/local/bin/claude-native && printf '%s\\n' '#!/bin/sh' 'unset FAKETIME_SHARED' 'exec /usr/local/bin/claude-native \"$@\"' > /usr/local/bin/claude && chmod +x /usr/local/bin/claude\n" if harness == "claude" else "")
        + ("COPY data/ /evidence/\nRUN chmod -R a-w /evidence\n" if offline else "COPY snapshot.json /app/snapshot.json\n")
        + 'ENTRYPOINT ["/opt/bench/relay.sh"]\n'
    )
    if not offline:
        shutil.copyfile(ROOT / "forecasting/mcp_bridge.py", env / "mcp_bridge.py")
    (env / "relay.sh").write_text(ENTRYPOINT)
    gateway = env / "gateway"
    gateway.mkdir()
    for name in ("gateway.py", "fixture.py", "wire.py", "search.py", "clock_policy.py"):
        if offline and (name == "search.py" or name == "fixture.py" and mode != "fixture"):
            continue
        shutil.copyfile(ROOT / "evaluation/cli" / name, gateway / name)
    (gateway / "boot.py").write_text(GATEWAY_BOOT)
    (gateway / "Dockerfile").write_text("FROM python:3.12-slim\nCOPY . /opt/\nENTRYPOINT [\"python\",\"-u\",\"/opt/boot.py\"]\n")
    # Main has only loopback, gateway is the only service with upstream networking.
    # The credentials and private journal are never mounted into main.
    service = {
        "services": {
            "main": {"network_mode": "none", "volumes": ["relay:/relay:ro"], "depends_on": ["gateway"],
                     "environment": {"LD_PRELOAD": "/opt/bench/libfaketime.so.1",
                         "FAKETIME": "@" + stamp(q["as_of"]).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                         "FAKETIME_DONT_FAKE_MONOTONIC": "1", "TZ": "UTC"}},
            "gateway": {
                "build": {"context": "./gateway"},
                "network_mode": "none" if mode == "fixture" else "bridge",
                "command": [model, mode, provider, q["as_of"]],
                "volumes": ["relay:/relay", "${BENCH_SECRETS_DIR}:/run/bench-secrets:ro", "${BENCH_WIRE_DIR}:/private-wire"],
            },
        },
        "volumes": {"relay": {}},
    }
    if offline:
        # The real cutoff belongs to the organizer. Keep a common sandbox clock across events.
        service["services"]["main"]["environment"]["FAKETIME"] = "@2000-01-01 00:00:00"
        service["services"]["gateway"]["volumes"][-1] = "${BENCH_WIRE_DIR}/" + q["id"] + ":/private-wire"
    if mode == "fixture":
        import shlex
        answer = json.dumps({"probabilities": {option: 1 / len(q["options"]) for option in q["options"]}})
        service["services"]["gateway"]["environment"] = {
            "BENCH_FIXTURE_MCP": "0" if offline else "1",
            "BENCH_FIXTURE_COMMAND": "printf %s " + shlex.quote(answer) + " > /app/prediction.json"
        }
    (env / "docker-compose.yaml").write_text(json.dumps(service, ensure_ascii=False, indent=2))


def adapter_args(harness, model):
    agent, _, version, namespace, dummy_key = AGENTS[harness]
    base = "http://127.0.0.1:8787" + ("" if harness in ("claude", "dsh") else "/v1")
    args = ["-a", PREINSTALLED_ADAPTERS.get(harness, agent), "-m", f"{namespace}/{model}",
            "--ak", f"version={version}", "--ak", f"base_url={base}",
            "--ak", "disable_web_search=true", "--ae", f"{dummy_key}=bench-isolated"]
    if harness == "pi":
        args += ["--ak", "model_api=openai-completions"]
    return args


def native_run(q, jobs, harness, model, provider, mode):
    agent, _, version, _, dummy_key = AGENTS[harness]
    wire = jobs / "gateway"
    wire.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="lolbench-native-") as tmp:
        tmp = Path(tmp)
        secrets = tmp / "secrets"
        secrets.mkdir(mode=0o700)
        if mode != "fixture":
            for name in {"DEEPSEEK_API_KEY", CREDENTIALS[provider]}:
                path = secrets / name
                path.write_text(os.environ[name])
                path.chmod(0o600)
        task = prepare(q, tmp, harness, model, provider, mode)
        shutil.copytree(task, jobs / "task-spec")
        env = {k: v for k, v in os.environ.items() if k not in {"DEEPSEEK_API_KEY", *CREDENTIALS.values()}}
        env.update(BENCH_SECRETS_DIR=str(secrets), BENCH_WIRE_DIR=str(wire), PYTHONPATH=str(ROOT))
        # A placeholder satisfies CLI auth setup without supplying any real key.
        env[dummy_key] = "bench-isolated"
        command = [
            "harbor", "run", "-p", str(task), *adapter_args(harness, model),
            "--disable-verification", "--agent-timeout-multiplier", "2", "--jobs-dir", str(jobs),
        ]
        subprocess.run(command, env=env, cwd=ROOT, check=True)
    trajectories = list(jobs.rglob("trajectory.json"))
    predictions = list(jobs.rglob("artifacts/app/prediction.json"))
    if len(trajectories) != 1 or len(predictions) != 1:
        raise ValueError(f"Official Harbor adapter did not return a prediction and ATIF; inspect {jobs}")
    trial_result = trajectories[0].parent.parent / "result.json"
    if not trial_result.is_file() or json.loads(trial_result.read_text()).get("exception_info") is not None:
        raise ValueError("Harbor trial failed")
    from harbor.models.trajectories import Trajectory
    result = Trajectory.model_validate_json(trajectories[0].read_text())
    if result.agent.name != agent or result.agent.version != version:
        raise ValueError("Unexpected official agent identity or version")
    if not (wire / "model-context.jsonl").is_file():
        raise ValueError("Gateway did not record model requests")
    events = [json.loads(line) for line in (wire / "model-context.jsonl").read_text().splitlines()]
    model_calls = {e["call_id"] for e in events
                   if e.get("type") == "request"
                   and e.get("provider") in ("deepseek", "fixture")
                   and e.get("route") not in ("/bench/search", "/bench/fetch")}
    if not any(e.get("type") == "response" and e.get("call_id") in model_calls
               and e.get("status") == 200 for e in events):
        raise ValueError("No successful model inference captured")
    if mode == "fixture" and not any(e.get("route") == "/bench/search" for e in events):
        raise ValueError("Fixture did not exercise the registered MCP search tool")
    return predictions[0], {
        "harness_version": result.agent.version,
        "harbor_adapter": agent,
        "harbor_version": "0.25.0",
        "search_transport": "mcp-stdio",
        "clock_policy": "process-clock+context-normalization-v1",
    }
