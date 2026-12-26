import { session } from "./state.js";
import { find } from "./selectors.js";
import { tag } from "../components/markup.js";

const desktopModes = {
  managed: ["Selected apps", "shield-check"],
  desktop: ["Local settings", "panels-top-left"],
  full: ["Full desktop access", "monitor"],
};

export function desktopMode(mode) {
  if (!Object.hasOwn(desktopModes, mode))
    return { label: "Not reported", symbol: "circle-help", code: "" };
  const [label, symbol] = desktopModes[mode];
  return { label, symbol, code: mode };
}

const powerFor = (a) => session.state.power && find("power", a.id);
const readinessLabel = (state) => ({
  locked: "Desktop locked", unavailable: "Agent unavailable", app_missing: "App missing",
  no_apps: "No apps allowed",
})[state];

export function agentVersion(a) {
  if (!a.agent_version) return "Version unknown";
  return "v" + a.agent_version + (a.compatible === false ? " · Incompatible" :
    a.compatible === true ? " · Compatible" : " · Unverified");
}

// Use the server summary for saved assignments, including read-only users.
// In an admin draft, newly added computers also need a local policy check.
export function restricted(a, flow) {
  if (!flow?.app_paths) return flow?.restricted_agent_ids?.includes(a.id) ?? false;
  const paths = flow.app_paths[a.platform];
  if (!paths) return true;
  if (a.poll_mode === "desktop") return !a.path_filter;
  return a.poll_mode !== "managed" || !paths.every(path => a.approved_apps?.includes(path));
}

export function readyCount(machines, flow) {
  return machines.filter(a => a && !blockedReason(a, flow)).length;
}

export function poolSummary(machines, flow) {
  const connected = machines.filter(a => a?.enabled && a.online).length;
  return `${readyCount(machines, flow)}/${machines.length} ready · ${connected} online`;
}

function blockedReason(a, flow) {
  if (!a.enabled) return "Disabled";
  if (a.busy && a.online) return "Busy";
  if ((flow?.approval || flow?.approval_preview) && a.approval_pause === false)
    return "Agent update required for approvals";
  if (a.online && a.compatible === false) return "Update required";
  const power = powerFor(a);
  if (power?.phase === "stopping") return "Stopping";
  if (a.online) {
    // A connected desktop can take work even if its power broker is offline.
    const blocked = readinessLabel(a.availability ?? power?.readiness);
    if (blocked) return blocked;
    if (restricted(a, flow)) return "App restrictions";
    return "";
  }
  if (powerLabel(power)) return powerLabel(power);
  return ["off", "suspended", "transitioning"].includes(power?.status)
    ? powerState(power.status) : "Offline";
}
function online(a, flow) {
  return blockedReason(a, flow) || "Available";
}
function computerStatus(a, flow) {
  const label = online(a, flow);
  return tag(label, label === "Busy" ? "blue" : label === "Available" ? "green" : "");
}
const powerState = (status) => ({
  off: "Powered off", suspended: "Suspended", running: "Running",
  transitioning: "Changing power state",
})[status] || "Unknown";
function powerLabel(p) {
  if (!p) return "";
  const phase = {
    starting: "Starting", stopping: "Stopping", failed: "Power request failed",
    timeout: "Power request timed out", offline: "Host offline",
  }[p.phase];
  return phase || readinessLabel(p.readiness) || (p.phase === "waiting" ? "Waiting for agent" : "");
}

export { computerStatus, online, powerFor, powerLabel, powerState };
