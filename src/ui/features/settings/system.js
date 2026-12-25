import { btn, row } from "../../components/markup.js";
import { joined, list } from "../../components/list.js";
import { agentVersion, computerStatus, readyCount } from "../../core/computers.js";
import { platforms } from "../../core/navigation.js";
import { admin } from "../../core/permissions.js";
import { session } from "../../core/state.js";

function guidance(agent, version) {
  if (!agent.enabled) return "Enable this computer before connecting.";
  if (!agent.agent_version) return "Start a current agent to report its version.";
  if (agent.compatible === false)
    return admin() ? "Install the matching download before starting." : "Ask an administrator for a matching download.";
  if (agent.compatible && version && agent.agent_version !== version)
    return "Patch versions differ. Use the server build for exact parity.";
  return "";
}

export function systemOverview() {
  const { agents, server_version: version } = session.state;
  const server = row("server", version ? "Server v" + version : "Server version unknown",
    `${readyCount(agents)} of ${agents.length} desktop agents ready · Major and minor versions must match.`,
    admin() ? btn("agentPackages", "Downloads", "download") : "", "blue");
  const machines = agents.map(a => row("monitor", a.name,
    joined([platforms[a.platform], agentVersion(a), guidance(a, version)].filter(Boolean)),
    computerStatus(a))).join("");
  return '<h2 class="group-title">System overview</h2>' + list(server + machines) +
    '<h2 class="group-title">Account and services</h2>';
}
