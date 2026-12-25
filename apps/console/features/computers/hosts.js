import { btn, esc, nameInput, note, row, select, tag, textBlock } from "../../components/markup.js";
import { hostTag, linkedComputers, modeBadge, powerProvider, providers } from "./inventory.js";
import { secret } from "../../components/secret.js";
import { form, modal } from "../../components/modal.js";
import { $, dlg } from "../../components/dom.js";
import { fmt } from "../../core/selectors.js";
import { powerState } from "../../core/computers.js";
import { setting } from "../../components/setting.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { moreActions } from "../../components/menu.js";
import { session } from "../../core/state.js";

const numericField = (name, title, min, max, value) =>
  `<label>${esc(title)}<input name="${name}" type="number" min="${min}" max="${max}" value="${esc(value)}" required></label>`;
const hostExample = (provider) => {
  const uuid = "00000000-0000-4000-8000-000000000001";
  const config = {
    parallels: { uuid }, hyperv: { uuid }, libvirt: { uuid },
    redfish: {host: "bmc.example.com", system: "System.Embedded.1", credentials_env: "BMC_LOGIN"},
    ipmi: {host: "ipmi.example.com", username: "relaydesk", password_env: "BMC_PASSWORD"},
    wol: { mac: "02:00:00:00:00:01", broadcast: "192.168.1.255" },
    azure: { subscription: uuid, group: "workers", name: "office" },
    aws: { region: "eu-central-1", instance: "i-0123456789abcdef0" },
    tart: { name: "office" },
    proxmox: { host: "pve.example.org", node: "node1", vmid: "101", token_env: "PVE_TOKEN" },
    vsphere: { host: "vcenter.example.org", vm: "vm-123", credentials_env: "VCENTER_AUTH" },
  }[provider];
  return JSON.stringify({ targets: { office: { provider, ...config } } }, null, 2);
};
function hostSetup(token, provider = "parallels") {
  const body =
    '<hr><h3>Set up the host</h3><p>On an always-on computer, save the token in host.token with access restricted to the host agent (chmod 600 host.token on macOS and Linux). Keep provider credentials on the host.</p>' +
    select("example", "Provider example", Object.entries(providers), provider) +
    '<p>Replace the sample values in host.json. Add a unique key per target. See docs/integrations/providers.md for prerequisites.</p>' +
    '<pre id="host-example"></pre>' +
    '<p>Run from the project directory. Use an HTTPS server URL for remote hosts.</p>' +
    textBlock(`python3 -m host --url ${location.origin} --token-file host.token --config host.json`) +
    '<p>Once connected, open Edit → Power management on a computer to assign its target.</p>';
  if (token) secret("Connect host agent", "Host token", token, body);
  else modal("Host setup", body);
  const example = dlg.querySelector("[name=example]");
  example.onchange = () => $("#host-example").textContent = hostExample(example.value);
  example.onchange();
}
function hostForm(h, readOnly = false) {
  const fields = (h ? row("server", h.name, "Last seen " + fmt(h.last_seen), hostTag(h)) :
    nameInput("Host name", "Mac mini 01") + select("example", "First provider", Object.entries(providers))) +
    '<div class="power-fields">' +
    numericField("max_starts", "Concurrent starts", 1, 100, h?.max_starts ?? 1) +
    numericField("max_running", "Running machines", 1, 1000, h?.max_running ?? 1) +
    "</div>";
  const targets = h ? (h.targets.map((t) => row("monitor", t.key, powerProvider(t.provider),
      tag(powerState(t.status)), "blue")).join("") || "<p>Waiting for the host to report targets.</p>") : "";
  if (readOnly) {
    modal("View host", fields + "<hr><h3>Approved targets</h3>" + targets);
    for (const input of dlg.querySelectorAll("input")) input.readOnly = true;
    return;
  }
  const linked = h ? linkedComputers(h) : [];
  const linkedRows = linked.map(a =>
    setting("editComputer:" + a.id, "monitor", a.name, modeBadge(a.poll_mode))).join("");
  const modes = h ? '<h3>Desktop mode</h3>' + (linkedRows ?
    `<small>Each linked computer reports its own mode. The host manages power.</small>
    <div class="agent-settings">${linkedRows}</div>` : "<p>No linked computers</p>") : "";
  form(h ? "Edit host" : "Add host",
    fields + modes + (h ? `<details class="pairing"><summary>Approved targets (${h.targets.length})</summary>${targets}</details>` :
      note("The provider selection opens a setup example after registration. You can combine providers in the local host configuration.")),
    h ? "Save changes" : "Create host token",
    async (d) => {
      const limits = {max_starts: Number(d.max_starts), max_running: Number(d.max_running)};
      if (limits.max_starts > limits.max_running)
        throw new Error("Concurrent starts cannot exceed running machines.");
      if (h) {
        await api(`/hosts/${h.id}/limits`, limits);
        return done("Host limits saved");
      }
      hostSetup((await api("/hosts", {name: d.name, ...limits})).token, d.example);
    }, h ? moreActions("Host", h, btn("hostSetup", "Setup guide", "book-open") +
      btn("rotateHost:" + h.id, "Rotate token", "refresh-cw") +
      btn("enableHost:" + h.id, h.enabled ? "Disable host" : "Enable host", h.enabled ? "ban" : "check"),
      !session.state.power.some(p => p.host_id === h.id)) : "");
}
function changeHost(h, rotate) {
  const title = rotate ? "Rotate host token" : h.enabled ? "Disable host" : "Enable host";
  form(title, note(h.name + (rotate
    ? " will lose access until you install the new token."
    : h.enabled ? " will no longer receive power requests." : " will be able to manage linked computers again.")),
    title, async () => {
      if (rotate) return hostSetup((await api(`/hosts/${h.id}/rotate`, {})).token);
      await api(`/hosts/${h.id}/enabled`, {enabled: !h.enabled});
      done(h.enabled ? "Host disabled" : "Host enabled");
    });
}

export { changeHost, hostForm, hostSetup, numericField };
