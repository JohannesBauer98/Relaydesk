import { esc, icon } from "../../components/markup.js";
import { platforms } from "../../core/navigation.js";
import { appName } from "./applications.js";

export function supportsApps(worker, paths) {
  return paths.every(path => worker.approved_apps?.includes(path));
}

// A single worker must have the complete selection. Never combine grants across machines.
export function managedGroup(os, paths, workers) {
  const matching = workers.filter(a => supportsApps(a, paths));
  const available = new Set(workers.flatMap(a => a.approved_apps || []));
  const choices = [...new Set([...available, ...paths])];
  const names = workers.map(a => a.name).join(", ");
  const header = `<div class="between"><strong>${platforms[os]} <span>${paths.length} / 6</span></strong>
    <small>${workers.length === 1 ? esc(names) : workers.length + " computers"}</small></div>`;
  if (!choices.length) {
    return `<section class="app-list" data-os="${os}">${header}
      <div class="no-grants">${icon("blocks")}<strong>No apps allowed yet</strong>
      <p>Open <b>Relaydesk Agent → App access</b> on ${esc(names)} and allow the apps this workflow needs.</p>
      <small>This list updates when the agent reports its changes.</small></div></section>`;
  }
  const rows = choices.map(path => {
    const picked = paths.includes(path);
    const missing = !available.has(path);
    const compatible = matching.filter(a => supportsApps(a, [path]));
    const disabled = !picked && (paths.length >= 6 || !compatible.length);
    const detail = missing ? "No longer allowed · Click to remove" :
      disabled ? (paths.length >= 6 ? "Six apps selected" : "No computer allows this combination") :
      workers.length > 1 ? compatible.map(a => a.name).join(", ") : "";
    const name = appName(path) || path;
    return `<button type="button" class="app-choice" data-pick="${esc(path)}" title="${esc(path)}"
      aria-pressed="${picked}" ${disabled ? "disabled" : ""}>
      <span class="app-initial" aria-hidden="true">${esc(Array.from(name)[0])}</span>
      <span>${esc(name)}${detail ? `<small>${esc(detail)}</small>` : ""}</span>
      ${icon(picked ? "square-check" : "square")}
    </button>`;
  }).join("");
  const ready = matching.some(a => a.online && a.desktop_readiness === "ready");
  const hint = !matching.length ? "No computer allows all selected apps. Update the selection or allow them in Relaydesk Agent." :
    !ready ? "No matching computer is ready. Runs will wait for an agent." :
    paths.length ? (workers.length === 1 ? "All selected apps are allowed on " + names :
      matching.length + " of " + workers.length + " computers allow this selection") :
    "Select at least one app.";
  return `<section class="app-list" data-os="${os}">${header}
    ${choices.length > 6 ? '<input type="search" placeholder="Search apps" aria-label="Search apps">' : ""}
    <div class="app-options">${rows}</div>
    <small hidden class="no-results">No matching apps</small>
    <small class="app-match" role="status">${icon(ready && paths.length ? "circle-check" : "info")}${esc(hint)}</small>
  </section>`;
}
