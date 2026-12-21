import { session } from "./state.js";
import { find } from "./selectors.js";
import { tag } from "../components/markup.js";

const powerFor = (a) => session.state.power && find("power", a.id);
function online(a) {
  if (!a.enabled) return "Disabled";
  if (a.busy && a.online) return "Busy";
  const power = powerFor(a);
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
  return phase || ({
    locked: "Desktop locked", unavailable: "Worker unavailable", app_missing: "App missing",
  })[p.readiness] || (p.phase === "waiting" ? "Waiting for worker" : "");
}

export { computerStatus, online, powerFor, powerLabel, powerState };
