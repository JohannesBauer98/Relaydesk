import { btn, esc, nameInput, note, row, select, tag } from "../../components/markup.js";
import { hostTag, linkedComputers, modeBadge, powerProvider } from "./inventory.js";
import { hostSetup } from "./host-setup.js";
import { providers } from "./providers.js";
import { form, modal } from "../../components/modal.js";
import { dlg } from "../../components/dom.js";
import { fmt } from "../../core/selectors.js";
import { powerState } from "../../core/computers.js";
import { setting } from "../../components/setting.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { moreActions } from "../../components/menu.js";
import { session } from "../../core/state.js";

const numericField = (name, title, min, max, value) =>
  `<label>${esc(title)}<input name="${name}" type="number" min="${min}" max="${max}" value="${esc(value)}" required></label>`;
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

export { changeHost, hostForm, numericField };
