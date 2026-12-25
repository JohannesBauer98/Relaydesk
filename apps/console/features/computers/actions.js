import { admin } from "../../core/permissions.js";
import { session } from "../../core/state.js";
import { agentDownloads, devicePlatform } from "./downloads.js";
import { form, modal } from "../../components/modal.js";
import { dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { secret } from "../../components/secret.js";
import { find, nameOf } from "../../core/selectors.js";
import { note } from "../../components/markup.js";
import { done } from "../../commands.js";
import { hostSetup } from "./host-setup.js";
import { changeHost, hostForm } from "./hosts.js";
import { powerForm } from "./power.js";
import { agentForm, deleteComputer } from "./settings.js";
import { agentDetail, desktopApps } from "./applications.js";
import { pairing } from "./pairing.js";

export const computersActions = {
  agentPackages() {
    if (admin()) modal("Agent downloads", agentDownloads(devicePlatform(), session.state.agent_packages, true));
  },
  host() {
    return hostForm();
  },
  hostSetup() {
    return hostSetup();
  },
  viewHost(k) {
    return hostForm(find("hosts", k), true);
  },
  editHost(k) {
    return hostForm(find("hosts", k), false);
  },
  deleteHost(k) {
    const h = find("hosts", k);
    form(
      "Delete host",
      note(`Delete “${h.name}” and revoke its token? This cannot be undone.`),
      "Delete host",
      async () => {
        await api("/hosts/" + k, {}, "DELETE");
        done("Host deleted");
      },
    );
    dlg.querySelector('[type="submit"]').className = "delete-confirm";
    return;
  },
  enableHost(k) {
    return changeHost(find("hosts", k), false);
  },
  rotateHost(k) {
    return changeHost(find("hosts", k), true);
  },
  power(k) {
    return powerForm(find("agents", k));
  },
  unlink(k) {
    return form(
      "Unlink target",
      note(
        "Stop managing power for " +
          nameOf("agents", k) +
          "? The agent stays registered.",
      ),
      "Unlink target",
      async () => {
        await api(`/agents/${k}/power`, { host_id: null });
        done("Target unlinked");
      },
    );
  },
  agent() {
    return agentForm();
  },
  editComputer(k) {
    return agentForm(find("agents", k));
  },
  deleteComputer(k) {
    return deleteComputer(find("agents", k));
  },
  desktopApps(k) {
    return desktopApps(find("agents", k));
  },
  viewComputer(k) {
    return agentDetail(find("agents", k));
  },
  rotate(k) {
    const agent = find("agents", k);
    return form(
      "Rotate token",
      note(
        "The existing token for " +
          agent.name +
          " will stop working. This may interrupt an active run.",
      ),
      "Rotate token",
      async () => {
        const r = await api(`/agents/${k}/rotate`, {});
        secret("Token rotated", "New agent token", r.token, pairing(agent));
      },
    );
  },
  switch(k) {
    const agent = find("agents", k);
    const title = agent.enabled ? "Disable computer" : "Enable computer";
    return form(
      title,
      note(
        agent.name +
          (agent.enabled
            ? " will lose access. Check any active runs for partial changes."
            : " can connect and claim jobs again."),
      ),
      title,
      async () => {
        await api(`/agents/${k}`, { enabled: !agent.enabled }, "PATCH");
        done("Computer updated");
      },
    );
  },
};
