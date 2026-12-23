"""Build an isolated Harbor environment with one pinned CLI and its own gateway."""
import json
from pathlib import Path
import shlex
import shutil
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "deepseek-flash"


class Harness(NamedTuple):
    name: str
    package: str
    version: str
    api: str
    credential: str
    adapter: str | None = None


AGENTS = {
    "codex": Harness("codex", "@openai/codex", "0.167.0", "openai", "OPENAI_API_KEY"),
    "claude": Harness("claude-code", "@anthropic-ai/claude-code", "2.1.319", "anthropic", "ANTHROPIC_API_KEY"),
    "pi": Harness("pi", "@earendil-works/pi-coding-agent", "0.85.1", "openai", "OPENAI_API_KEY",
                  "forecasting.preinstalled:PreinstalledPi"),
    "kimi": Harness("kimi-code", "@moonshot-ai/kimi-code", "2.5.2", "openai", "KIMI_MODEL_API_KEY",
                    "forecasting.preinstalled:PreinstalledKimi"),
    "mcode": Harness("mcode", "@minimax-ai/code", "0.9.2", "openai", "OPENAI_API_KEY",
                     "forecasting.preinstalled:PreinstalledMCode"),
    "dsh": Harness("dsh", "@deepseek-ai/dsh", "0.3.0-rc.4", "anthropic", "ANTHROPIC_API_KEY",
                   "forecasting.preinstalled:DeepSeekHarness"),
}

ENTRYPOINT = """#!/bin/sh
set -eu
socat TCP4-LISTEN:8787,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/relay/inference &
exec "$@"
"""


def configure_native(q, task, harness, model, mode="live"):
    env = task / "environment"
    agent = AGENTS[harness]
    (env / "Dockerfile").write_text(
        "FROM node:24-bookworm-slim\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv socat curl git ripgrep tmux asciinema sudo && rm -rf /var/lib/apt/lists/*\n"
        f"RUN npm install -g {agent.package}@{agent.version}\n"
        + ("RUN npm install --prefix /tmp/harbor-pi-mcp-adapter --ignore-scripts pi-mcp-adapter@2.34.0\n" if harness == "pi" else "")
        + "RUN useradd --create-home --shell /bin/bash agent && mkdir -p /app /opt/bench && chown agent:agent /app\n"
        + ("RUN mkdir -p /home/agent/.nvm && echo 'export PATH=/usr/local/bin:$PATH' > /home/agent/.nvm/nvm.sh\n" if harness == "mcode" else "")
        + "COPY relay.sh /opt/bench/relay.sh\n"
        "RUN chmod +x /opt/bench/relay.sh\n"
        "WORKDIR /app\n"
        "RUN arch=$(dpkg --print-architecture) && curl -fsSL --retry 3 --max-time 30 https://deb.debian.org/debian/pool/main/f/faketime/libfaketime_0.9.10-2.1_${arch}.deb -o /tmp/libfaketime.deb && dpkg -i /tmp/libfaketime.deb && rm /tmp/libfaketime.deb && ln -s \"$(find /usr/lib -name libfaketime.so.1 -print -quit)\" /opt/bench/libfaketime.so.1\n"
        # Claude's launcher may inherit a stale libfaketime shared-memory handle.
        # Reset only that handle; the native binary, adapter and clock policy stay unchanged.
        + ("RUN mv /usr/local/bin/claude /usr/local/bin/claude-native && printf '%s\\n' '#!/bin/sh' 'unset FAKETIME_SHARED' 'exec /usr/local/bin/claude-native \"$@\"' > /usr/local/bin/claude && chmod +x /usr/local/bin/claude\n" if harness == "claude" else "")
        + "COPY data/ /evidence/\nRUN chmod -R a-w /evidence\n"
        + 'ENTRYPOINT ["/opt/bench/relay.sh"]\n'
    )
    (env / "relay.sh").write_text(ENTRYPOINT)
    gateway = env / "gateway"
    gateway.mkdir()
    modules = ["relay.py", "wire.py", "clock_policy.py"]
    if mode == "fixture":
        modules.append("fixture.py")
    for name in modules:
        shutil.copyfile(Path(__file__).with_name("gateway") / name, gateway / name)
    (gateway / "Dockerfile").write_text(
        'FROM python:3.12-slim\nWORKDIR /opt\nCOPY . gateway/\nENTRYPOINT ["python","-u","-m","gateway.relay"]\n')
    # Main has only loopback, gateway is the only service with upstream networking.
    # The credentials and private journal are never mounted into main.
    service = {
        "services": {
            "main": {"network_mode": "none", "volumes": ["relay:/relay:ro"], "depends_on": ["gateway"],
                     "environment": {"LD_PRELOAD": "/opt/bench/libfaketime.so.1",
                         "FAKETIME": "@2000-01-01 00:00:00",
                         "FAKETIME_DONT_FAKE_MONOTONIC": "1", "TZ": "UTC"}},
            "gateway": {
                "build": {"context": "./gateway"},
                "network_mode": "none" if mode == "fixture" else "bridge",
                "command": [model, mode],
                "volumes": ["relay:/relay", "${BENCH_SECRETS_DIR}:/run/bench-secrets:ro", "${BENCH_WIRE_DIR}/" + task.name + ":/private-wire"],
            },
        },
        "volumes": {"relay": {}},
    }
    if mode == "fixture":
        answer = json.dumps({"probabilities": {option: 1 / len(q["options"]) for option in q["options"]}})
        service["services"]["gateway"]["environment"] = {
            "BENCH_FIXTURE_COMMAND": "printf %s " + shlex.quote(answer) + " > /app/prediction.json"
        }
    (env / "docker-compose.yaml").write_text(json.dumps(service, ensure_ascii=False, indent=2))


def adapter_args(harness, model):
    agent = AGENTS[harness]
    base = "http://127.0.0.1:8787" + ("" if agent.api == "anthropic" else "/v1")
    args = ["-a", agent.adapter or agent.name, "-m", f"{agent.api}/{model}",
            "--ak", f"version={agent.version}", "--ak", f"base_url={base}",
            "--ak", "disable_web_search=true", "--ae", f"{agent.credential}=bench-isolated"]
    if harness == "pi":
        args += ["--ak", "model_api=openai-completions"]
    return args
