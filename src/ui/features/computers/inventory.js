import { btn, esc, icon, tag, tile } from "../../components/markup.js";
import { admin } from "../../core/permissions.js";
import { find, fmt } from "../../core/selectors.js";
import { session } from "../../core/state.js";
import { empty } from "../../components/list.js";

const providers = {
  parallels: "Parallels Desktop", hyperv: "Hyper-V", proxmox: "Proxmox VE",
  vsphere: "VMware vSphere", azure: "Microsoft Azure", aws: "AWS EC2",
  wol: "Wake-on-LAN", redfish: "Redfish", ipmi: "IPMI", tart: "Tart", libvirt: "libvirt",
};
const powerProvider = (code) => Object.hasOwn(providers, code) ? providers[code] : code;
const hostStatus = (h) => !h.enabled ? "Disabled" : h.online ? "Online" : "Offline";
const hostTag = (h) => tag(hostStatus(h), h.enabled && h.online ? "green" : "");
const desktopModes = {
  managed: ["Selected apps", "shield-check"],
  desktop: ["Worker settings", "panels-top-left"],
  full: ["Full desktop access", "monitor"],
};
function modeBadge(mode) {
  const known = Object.hasOwn(desktopModes, mode);
  const [label, symbol] = known ? desktopModes[mode] : ["Not reported", "circle-help"];
  return `<span class="desktop-mode ${known ? mode : ""}">${icon(symbol)}${label}</span>`;
}
function computerTable(name, rows, host = false) {
  return `<section class="flow-list"><div class="flow-table computer-table${host ? " host-table" : ""}">
    <div class="flow-row flow-head"><span>${name}</span><span>Desktop mode</span>${host ? "<span>Power control</span>" : ""}<span>Last seen</span><span>Status</span><span>Actions</span></div>
    ${rows.join("")}</div></section>`;
}
function computerRow(item, subtitle, modes, status, power = "") {
  const type = power ? "Host" : "Computer";
  const action = admin() ? btn("edit" + type + ":" + item.id, "Edit", "pencil")
    : btn("viewComputer:" + item.id, "View");
  return `<div class="flow-row">
    <div class="flex">${power ? tile("server") : tile("monitor", "blue")}<div><strong>${esc(item.name)}</strong><small>${esc(subtitle)}</small></div></div>
    <div class="mode-cell">${modes}</div>${power ? `<div class="provider-cell">${power}</div>` : ""}
    <div class="last-seen">${esc(fmt(item.last_seen))}</div><div>${status}</div><div class="buttons">${action}</div></div>`;
}
function linkedComputers(h) {
  return session.state.power.filter(p => p.host_id === h.id).map(p => find("agents", p.agent_id)).filter(Boolean);
}
function hostList() {
  if (!admin()) return "";
  const hosts = session.state.hosts || [];
  return '<h2 class="group-title">Host agents</h2>' +
    (hosts.length ? computerTable("Host", hosts.map(h => {
      const linked = linkedComputers(h);
      const modes = [...new Set(linked.map(a => a.poll_mode))].map(modeBadge).join("");
      const power = [...new Set(h.targets.map(t => t.provider))].map(code =>
        `<span class="flex">${icon("power")}${esc(powerProvider(code))}</span>`).join("");
      return computerRow(h, linked.length + (linked.length === 1 ? " linked computer" : " linked computers"),
        modes || "No linked computers", hostTag(h), power || "No targets");
    }), true) : empty("server", "No hosts connected",
      "Add a host to start virtual machines or wake physical computers on demand."));
}

export { computerRow, computerTable, desktopModes, hostList, hostStatus, hostTag, linkedComputers, modeBadge, powerProvider, providers };
