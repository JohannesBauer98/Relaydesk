import { esc, icon, note, tag } from "../../components/markup.js";
import { platforms } from "../../core/navigation.js";
import { fmt } from "../../core/selectors.js";
import { admin } from "../../core/permissions.js";

export function appName(path) {
  return path.split(/[\\/]/).pop().replace(/\.(app|exe)$/i, "") || path;
}

export function appRow(path, compact = false) {
  const name = appName(path);
  return `<div class="app-entry" title="${esc(path)}">
    <span class="app-initial" aria-hidden="true">${esc(Array.from(name)[0])}</span>
    <div><strong>${esc(name)}</strong>${compact ? "" : `<code>${esc(path)}</code>`}</div>
    ${compact ? tag("Allowed", "green", "check") : ""}
  </div>`;
}

function report(a, legacy) {
  const paths = a.approved_apps || [];
  const full = a.poll_mode === "full";
  const managed = a.poll_mode === "managed";
  const mode = full ? "Full desktop access" : managed ? "Selected apps" :
    a.poll_mode === "desktop" ? "Worker settings" : "Not reported";
  const status = a.apps_reported_at ? "Last synced " + fmt(a.apps_reported_at) : "Waiting for agent report";
  const names = paths.map(appName);
  const items = paths.map((path, i) => appRow(path, names.indexOf(names[i]) === names.lastIndexOf(names[i]))).join("");
  const message = full ? "The agent can control the entire desktop. Full-screen screenshots are sent to the server and OpenAI." :
    managed ? "No apps allowed. Runs will wait until the agent reports an allowed app." :
    a.poll_mode === "desktop" ? "This worker uses local settings and does not report individual apps." :
    "Start Relaydesk Agent on this computer to report its access.";
  const limit = legacy?.[a.platform];
  const incompatible = legacy && (!limit || full || (managed && !limit.every(path => paths.includes(path))));
  return `<section class="app-list access-report" data-os="${a.platform}">
    <div class="between"><strong>${esc(a.name)}</strong><small>${platforms[a.platform]}</small></div>
    <div class="access-mode ${full ? "full" : ""}">${icon(full ? "monitor" : "blocks")}${mode}${managed ? " (" + paths.length + ")" : ""}</div>
    ${managed && items ? `<div class="access-items">${items}</div>` : `<p>${message}</p>`}
    ${incompatible ? note("This computer cannot run the workflow with its saved restrictions.") : ""}
    <small>${a.online ? "" : "Offline · "}${esc(status)}</small>
  </section>`;
}

export function appSummary(f, machines) {
  if (!admin()) return "";
  const legacy = f?.app_paths;
  return `<div class="between access-title"><strong>Agent access</strong>${tag("Read only", "", "lock-keyhole")}</div>
    <p>Change access in <b>Relaydesk Agent → App access</b> on each computer.</p>
    ${machines.map(a => report(a, legacy)).join("") || note("Select a computer to see its access.")}
    ${legacy ? note("This older workflow is also limited to the following apps. These limits are preserved when you save.") +
      Object.entries(legacy).map(([os, paths]) => `<section class="app-list"><div class="between"><strong>${platforms[os]}</strong></div>${paths.map(path => appRow(path)).join("")}</section>`).join("") : ""}`;
}
