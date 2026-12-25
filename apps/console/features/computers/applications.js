import { details } from "../../components/list.js";
import { $ } from "../../components/dom.js";
import { find, fmt } from "../../core/selectors.js";
import { note, row, tag } from "../../components/markup.js";
import { appRow } from "../workflows/applications.js";
import { modal } from "../../components/modal.js";
import { agentVersion, computerStatus } from "../../core/computers.js";
import { platforms } from "../../core/navigation.js";
import { desktopModes } from "./inventory.js";
import { admin } from "../../core/permissions.js";
import { pairing } from "./pairing.js";

function accessReport(a, showComputer = true) {
  if (!a || a.poll_mode !== "managed" || !a.approved_apps)
    return note("No managed app report available.");
  const apps = a.approved_apps;
  const computer = row("monitor", a.name, platforms[a.platform] + " · Selected apps", computerStatus(a), "blue");
  return (showComputer ? computer : "") +
    `<hr><div class="between"><h3>Allowed apps (${apps.length})</h3>${tag("Read only", "", "lock-keyhole")}</div>` +
    note("Manage access in Relaydesk Agent → App access on " + a.name + ".") +
    `<section class="app-list">${apps.map(path => appRow(path)).join("") || "<small>No apps allowed on this computer.</small>"}</section>
    <p>New workflows use these permissions when the agent accepts a job. Older workflows may have additional limits.</p>
    <hr><small>${a.online ? "" : "Offline · "}${a.apps_reported_at ? "Last synced " + fmt(a.apps_reported_at) : "Waiting for a local report"}</small>`;
}

function desktopApps(a) {
  modal("App access", `<div id="app-report" data-agent="${a.id}">${accessReport(a)}</div>`);
}

function refreshAppAccess() {
  const panel = $("#app-report");
  if (!panel) return;
  panel.innerHTML = accessReport(find("agents", Number(panel.dataset.agent)));
  lucide.createIcons();
}

function agentDetail(a) {
  modal(
    "View computer",
    row("monitor", a.name, "Last seen " + fmt(a.last_seen), computerStatus(a), "blue") +
      details([["Platform", platforms[a.platform]], ["Agent", agentVersion(a)], ["Desktop mode", desktopModes[a.poll_mode]?.[0] || "Not reported"]]) +
      (admin() ? (a.poll_mode === "managed" ? accessReport(a, false) : "") + pairing(a, false) : ""),
  );
}

export { agentDetail, desktopApps, refreshAppAccess };
