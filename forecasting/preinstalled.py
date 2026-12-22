"""Run pinned CLIs in images without runtime network installation.

Pi, Kimi and MCode extend Harbor 0.25 adapters. dsh runs its own headless
CLI through Harbor's installed-agent interface.
"""
from harbor.agents.installed.pi import Pi
from harbor.agents.installed.kimi_code import KimiCode
from harbor.agents.installed.mcode import MCode
from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.agent_auth_resolution import ModelConnectionSpec
from harbor.models.trial.paths import EnvironmentPaths
import shlex


class DeepSeekHarness(BaseInstalledAgent):
    """Run DeepSeek's shipped headless profile behind the trial-local gateway."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(base_url_destination_names={"default": "DEEPSEEK_BASE_URL"})

    @staticmethod
    def name():
        return "dsh"

    async def install(self, environment):
        result = await environment.exec("dsh --version")
        if result.return_code or result.stdout.strip() != self._version:
            raise ValueError("Wrong DeepSeek Harness version")

    @with_prompt_template
    async def run(self, instruction, environment, context):
        if self._parse_model_name(self.model_name)[1] != "deepseek-flash":
            raise ValueError("This pinned dsh profile only supports deepseek-flash")
        # The title plugin makes a second, unrelated model call. Disable it,
        # the package inventory and web tools through dsh's profile overlay.
        patch = "".join(f"- id: {plugin}\n  disabled: true\n" for plugin in
                        ("session-title-llm", "tool-web", "plugin-package-inventory-deepseek"))
        await self.exec_as_agent(
            environment,
            command="set -eo pipefail; printf %s " + shlex.quote(patch) + " > /tmp/offline.patch.yml; "
                    "dsh headless --patch /tmp/offline.patch.yml --json --permission-mode danger-full-access "
                    "--approval-policy never " + shlex.quote(instruction)
                    + " 2>&1 | tee /logs/agent/dsh.jsonl",
            env={"DEEPSEEK_API_KEY": "bench-isolated",
                 "DEEPSEEK_BASE_URL": self.model_connection.candidate_base_url,
                 "DSH_TELEMETRY_MODE": "DISABLED"},
        )


class PreinstalledMCode(MCode):
    def get_version_command(self):
        return "mcode --version"

    async def install(self, environment):
        result = await environment.exec(self.get_version_command())
        if result.return_code or self.parse_version(result.stdout) != self._version:
            raise ValueError("Wrong MiniMax Code version")


class PreinstalledPi(Pi):
    async def install(self, environment):
        result = await environment.exec("pi --version && test -f /tmp/harbor-pi-mcp-adapter/node_modules/pi-mcp-adapter/index.ts")
        if result.return_code or self.parse_version(result.stdout or "") != self._version:
            raise RuntimeError("Pinned Pi or Harbor's MCP adapter was not preinstalled")


class PreinstalledKimi(KimiCode):
    async def install(self, environment):
        result = await environment.exec("kimi --version")
        if result.return_code or self.parse_version(result.stdout or "") != self._version:
            raise RuntimeError("Pinned Kimi Code was not preinstalled")
        # Native Kimi config; do not advertise its uncontrolled web tools.
        config = shlex.quote(str(EnvironmentPaths.agent_dir / ".kimi-code"))
        await self.exec_as_agent(
            environment,
            command=f"mkdir -p {config} && printf '%s\\n' '[tools]' 'disabled = [\"WebSearch\", \"FetchURL\"]' > {config}/config.toml",
        )
