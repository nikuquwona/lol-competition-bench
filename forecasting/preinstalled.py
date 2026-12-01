"""Keep official adapters; skip only their redundant networked installation step.

Harbor 0.25.0 Pi and Kimi always install from the network during setup. Our
Docker image already contains their pinned packages, and agent runtime has no
network. All MCP registration, prompts, execution and ATIF remain upstream.
"""
from harbor.agents.installed.pi import Pi
from harbor.agents.installed.kimi_code import KimiCode
from harbor.models.trial.paths import EnvironmentPaths
import shlex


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
