import { endpoint } from "../../core/api.js";
import { icon } from "../../components/markup.js";
import { platforms } from "../../core/navigation.js";

function devicePlatform() {
  const hints = navigator.userAgentData;
  const os = hints?.platform || navigator.platform;
  if (hints?.mobile || /Android|iPhone|iPad|iPod|CrOS/i.test(navigator.userAgent))
    return "";
  if (/^Win/i.test(os)) return "windows";
  if (/^Mac/i.test(os) && navigator.maxTouchPoints <= 1) return "macos";
  if (/^Linux/i.test(os)) return "linux";
  return "";
}

const marks = {
  windows: '<path fill="#1685e5" d="M1 1h14v14H1zM17 1h14v14H17zM1 17h14v14H1zM17 17h14v14H17z"/>',
  macos: '<path fill="currentColor" d="M16 8Q16 2 23 0Q23 6 16 8M16 10C5 4 0 15 5 24Q9 33 14 30Q16 29 20 31Q25 33 29 23Q20 19 27 11Q23 7 16 10Z"/>',
  linux: `<path fill="currentColor" d="M8 12Q7 1 16 1Q25 1 24 12C25 17 35 28 24 30H8C-3 28 7 17 8 12"/>
    <ellipse cx="16" cy="21" rx="8" ry="9" fill="white"/>
    <path stroke="white" stroke-width="4" stroke-linecap="round" d="M13 9v1m6-1v1"/>
    <path fill="#f3ab21" d="M11 12Q16 9 21 12L16 15Z M1 30L7 24 13 31Z M31 30L25 24 19 31Z"/>`,
  cli: `<rect y="3" width="32" height="26" rx="5" fill="#303544"/>
    <path stroke="white" fill="none" stroke-linecap="round" d="M7 11l5 5-5 5m9 0h8"/>`,
};

function agentDownloads(device, packages = [], updating = false) {
  const cards = Object.entries(marks).map(([target, mark]) => {
    const current = target === device;
    const ready = packages.includes(target);
    const label = target === "cli" ? "CLI" : platforms[target];
    const kind = ready ? (target === "cli" ? "Command line" : "Desktop app") : "Source";
    return `<a download="Relaydesk-${target}${ready ? "" : "-source"}.zip"
        href="${endpoint("/agents/downloads/")}${target}${ready ? "" : "?source=true"}"
        class="agent-download${current ? " detected" : ""}">
      <svg aria-hidden="true" viewBox="0 0 32 32">${mark}</svg>
      <span><strong>${label}</strong>${current ? '<span class="device-label">This device</span>' : ""}
        <small>${kind} · ZIP${target === "linux" ? " · X11" : ""}</small></span>
      ${icon("download")}
    </a>`;
  });
  return `<section class="agent-downloads">
    <h3>Download Relaydesk Agent</h3>
    <p>Install the agent on the computer you want to connect.${packages.length < 4 ? " Source ZIPs include setup instructions." : ""}</p>
    <div>${cards.join("")}</div>
    <p class="agent-token-hint">${icon("info")}${updating ? "Stop the agent before updating. Replace the app and helper together, keep the registration and verify before restarting." : "After registration, use the one-time token to connect the agent."}</p>
  </section>`;
}

export { agentDownloads, devicePlatform };
