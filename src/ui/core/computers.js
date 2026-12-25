import { session } from "./state.js";
import { find } from "./selectors.js";
import { tag } from "../components/markup.js";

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

function online(a) {
  if (!a.enabled) return "Disabled";
  if (a.busy && a.online) return "Busy";
  if (a.online && a.compatible === false) return "Update required";
  const power = powerFor(a);
  if (a.online && power?.phase !== "stopping") {
    const blocked = readinessLabel(a.availability);
    if (blocked) return blocked;
  }
  if (powerLabel(power)) return powerLabel(power);
  if (a.online) return "Available";
  return ["off", "suspended", "transitioning"].includes(power?.status)
    ? powerState(power.status) : "Offline";
}
function computerStatus(a) {
  const label = online(a);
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
