import { session } from "../../core/state.js";
import { btn, check, note, row, select, tag } from "../../components/markup.js";
import { nameOf } from "../../core/selectors.js";
import { computerStatus, powerFor, powerLabel, powerState } from "../../core/computers.js";
import { form, modal } from "../../components/modal.js";
import { platforms } from "../../core/navigation.js";
import { joined } from "../../components/list.js";
import { hostStatus, powerProvider } from "./inventory.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { $, dlg } from "../../components/dom.js";
import { numericField } from "./hosts.js";

function preparingRun(r) {
  if (r.status !== "queued") return "";
  const p = session.state.power?.find((item) => item.run_id === r.id);
  if (!p) return "";
  return '<h2>Preparing computer</h2>' +
    row("monitor", nameOf("agents", p.agent_id), powerState(p.status),
      tag(powerLabel(p) || "Waiting for worker", "blue"), "blue") + "<hr>";
}
function powerForm(a) {
  const current = powerFor(a);
  const unlink = current ? btn("unlink:" + a.id, "Unlink target") : "";
  const assigned = new Set((session.state.power || [])
    .filter((p) => p.agent_id !== a.id)
    .map((p) => p.host_id + "/" + p.target));
  const hosts = (session.state.hosts || [])
    .filter((h) => h.enabled)
    .map((h) => ({
      ...h,
      targets: h.targets.filter((t) => !assigned.has(h.id + "/" + t.key)),
    }))
    .filter((h) => h.targets.length);
  if (!hosts.length || (current && !hosts.some((h) =>
      h.id === current.host_id && h.targets.some((t) => t.key === current.target))))
    return modal("Power management",
      note(current ? "The linked target is unavailable. Check the host configuration or unlink this computer." :
        "No approved targets are available. Connect an enabled host with an unassigned target."),
      unlink || btn("host", "Add host", "server", "primary"));
  // Never preselect an arbitrary machine when multiple hosts or targets match.
  const choices = (items, prompt) => items.length > 1 ? [["", prompt], ...items] : items;
  form("Power management",
    row("monitor", a.name, platforms[a.platform], computerStatus(a), "blue") +
    select("host_id", "Host agent", choices(hosts.map((h) => [h.id, joined([h.name, hostStatus(h)])]), "Choose a host"), current?.host_id) +
    '<div id="power-target"></div><div id="power-options"></div>' +
    (unlink ? '<div class="buttons">' + unlink + "</div>" : ""),
    "Save settings", async (d) => {
      await api(`/agents/${a.id}/power`, {
        host_id: Number(d.host_id), target: d.target,
        auto_start: !!d.auto_start, auto_resume: !!d.auto_resume,
        idle_action: d.idle_action || "none", idle_minutes: Number(d.idle_minutes || 10),
        startup_timeout: Number(d.startup_timeout),
      });
      done("Power settings saved");
    });
  const host = dlg.querySelector("[name=host_id]");
  function targets() {
    const h = hosts.find((item) => item.id === Number(host.value));
    $("#power-options").replaceChildren();
    $("#power-target").replaceChildren();
    if (!h) return;
    $("#power-target").innerHTML = select("target", "Approved target",
      choices(h.targets.map((t) => [t.key, joined([t.key, powerProvider(t.provider), powerState(t.status)])]), "Choose a target"),
      current?.host_id === h.id ? current.target : "");
    const target = dlg.querySelector("[name=target]");
    function options() {
      const t = h.targets.find((item) => item.key === target.value);
      if (!t) return $("#power-options").replaceChildren();
      const saved = current?.host_id === h.id && current.target === t.key ? current : null;
      const supports = (action) => t.actions.includes(action);
      const idle = [["none", "Keep running"]];
      if (supports("suspend")) idle.push(["suspend", "Suspend"]);
      if (supports("shutdown")) idle.push(["shutdown", t.provider === "azure" ? "Deallocate" : t.provider === "aws" ? "Stop instance" : "Shut down"]);
      $("#power-options").innerHTML =
        (supports("resume") ? check("auto_resume", "Resume when a job is waiting", saved?.auto_resume ?? true) : "") +
        (supports("start") || supports("wake") ? check("auto_start",
          supports("wake") ? "Send Wake-on-LAN when a job is waiting" : "Start if powered off",
          saved?.auto_start ?? false) : "") +
        numericField("startup_timeout", "Wait for worker readiness (seconds)", 30, 3600, saved?.startup_timeout ?? 180) +
        (idle.length > 1 ? '<div class="power-fields">' +
          select("idle_action", "After the last job", idle, saved?.idle_action) +
          numericField("idle_minutes", "Idle time (minutes)", 1, 1440, saved?.idle_minutes ?? 10) + "</div>" +
          note("Use dedicated machines. Starting a cloud VM may incur charges. Idle actions can interrupt other users.") :
          note("This target does not support idle power actions."));
      const action = dlg.querySelector("[name=idle_action]");
      if (action) {
        const minutes = dlg.querySelector("[name=idle_minutes]");
        action.onchange = () => minutes.disabled = action.value === "none";
        action.onchange();
      }
    }
    target.onchange = options;
    options();
  }
  host.onchange = targets;
  targets();
}

export { powerForm, preparingRun };
