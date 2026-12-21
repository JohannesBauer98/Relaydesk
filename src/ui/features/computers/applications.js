import { details } from "../../components/list.js";
import { $ } from "../../components/dom.js";
import { find, fmt } from "../../core/selectors.js";
import { esc, icon, note, row } from "../../components/markup.js";
import { appName } from "../workflows/applications.js";
import { form, modal, toast } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { computerStatus } from "../../core/computers.js";
import { platforms } from "../../core/navigation.js";
import { desktopModes } from "./inventory.js";
import { admin } from "../../core/permissions.js";
import { pairing } from "./pairing.js";

function managedSummary(a) {
  if (!a.desktop_apps) return "";
  const status = !a.online ? "Offline" : ({
    ready: "Ready", locked: "Session locked", app_missing: "App missing",
  })[a.desktop_readiness] || "Check desktop permissions";
  return `<hr><h3>Managed desktop apps</h3>
    <p>List approved apps in each workflow. This worker skips workflows that use worker settings.</p>` +
    details([["Desktop", status], ["Approved apps", String(a.approved_apps.length)]]);
}

function localAppPath(input, platform) {
  let path = input.trim();
  if (/^file:\/\/(localhost)?\//i.test(path)) {
    if (/[?#]/.test(path)) return "";
    try {
      path = decodeURIComponent(path.replace(/^file:\/\/(localhost)?/i, ""));
    } catch {
      return "";
    }
  }
  if (/[\x00-\x1f\x7f]/.test(path)) return "";
  if (platform === "windows") {
    return path.replace(/^\/(?=[a-z]:\/)/i, "").replaceAll("/", "\\");
  }
  if (platform === "linux") return path;
  path = path.replace(/\/$/, "");
  return /^\/(System\/)?Applications\/[^/.][^/]*\.app$/.test(path) ? path : "";
}

function manualStatus(status) {
  return ({
    approved: "Approved", pending: "Waiting for Mac", unavailable: "Missing or unsupported",
  })[status] || "Check on save";
}

function refreshManualStatus() {
  const list = $("#manual-apps");
  if (!list) return;
  const reported = find("agents", Number(list.dataset.agent))?.manual_apps;
  for (const row of list.children) {
    const status = reported?.[row.dataset.path];
    if (status) row.querySelector("small").textContent = manualStatus(status);
  }
}

function bindManualApps(a, selected, catalog) {
  const list = $("#manual-apps");
  const input = $("#app-link");
  const error = $("#app-link-error");
  const renderList = () => {
    list.innerHTML = [...selected].map(path =>
      `<div class="app-entry" data-path="${esc(path)}">
        <span class="app-initial">${esc(appName(path)[0])}</span>
        <div><strong>${esc(appName(path))}</strong><code>${esc(path)}</code>
        <small>${a.approved_apps.includes(path) ? "Approved" : catalog.has(path) ? "Save to approve" : manualStatus(a.manual_apps?.[path])}</small></div>
        <button type="button" class="bare danger" aria-label="Remove ${esc(appName(path))}">${icon("trash-2")}</button>
      </div>`).join("");
    refreshManualStatus();
    lucide.createIcons();
  };
  const add = () => {
    const value = localAppPath(input.value, a.platform);
    const same = path => a.platform === "linux" ? path === value : path.toLowerCase() === value.toLowerCase();
    const path = a.desktop_apps.find(same) || value;
    if (!value) error.textContent = "Paste a local app path or file link.";
    else if ([...selected].some(same)) error.textContent = "This app has already been added.";
    else if (!catalog.has(path) && !a.manual_apps)
      error.textContent = "This worker has not reported that app. Check the installation path.";
    else if (!catalog.has(path) && [...selected].filter(p => !catalog.has(p)).length >= 32)
      error.textContent = "This Mac already has 32 custom apps.";
    else {
      selected.add(path);
      input.value = "";
      error.textContent = "";
      renderList();
    }
    input.focus();
  };
  $("#add-app-link").onclick = add;
  input.oninput = () => error.textContent = "";
  input.onkeydown = e => {
    if (e.key === "Enter") {
      e.preventDefault();
      add();
    }
  };
  list.onclick = e => {
    const button = e.target.closest("button");
    if (button) {
      selected.delete(button.closest("[data-path]").dataset.path);
      renderList();
    }
  };
  renderList();
}

function desktopApps(a) {
  if (!a.desktop_apps) return toast("Refresh the computer details.");
  const catalog = new Set(a.desktop_apps);
  const selected = new Set([...a.approved_apps, ...Object.keys(a.manual_apps || {})]);
  const example = {
    macos: "file:///Applications/Microsoft%20Excel.app",
    windows: "file:///C:/Windows/System32/notepad.exe",
    linux: "file:///usr/bin/evince",
  }[a.platform];
  form("Desktop apps · " + a.name,
    `<p>Add the apps this computer may use. Each workflow can use a subset.</p>
    <div class="manual-app-section">
      <label for="app-link">Local app URL</label>
      <div class="app-link-row"><input id="app-link" maxlength="3072" autocomplete="off" spellcheck="false"
        placeholder="${example}" aria-describedby="app-link-help app-link-error">
        <button type="button" id="add-app-link">${icon("plus")}Add app</button></div>
      <small id="app-link-help">${a.platform === "macos"
        ? "Paste a file:// link or copy the app’s path in Finder with ⌥⌘C."
        : "Paste a file:// link or the full installation path on this computer."}</small>
      <div id="app-link-error" role="status"></div>
      <div id="manual-apps" data-agent="${a.id}"></div></div>` +
    note("Desktop apps can access signed-in accounts and files. Only the selected window and app launcher are sent to OpenAI."),
    "Save app access", async () => {
      if ($("#app-link").value.trim()) throw new Error("Add the app or clear the URL before saving.");
      const result = await api("/agents/" + a.id + "/apps", {
        paths: [...selected].filter(path => catalog.has(path)),
        manual: [...selected].filter(path => !catalog.has(path)),
      }, "PUT");
      done(Object.values(result.manual_apps || {}).includes("pending")
        ? "Saved. The Mac will check the added apps." : "App access updated");
    },
  );
  bindManualApps(a, selected, catalog);
}

function agentDetail(a) {
  modal(
    "View computer",
    row("monitor", a.name, "Last seen " + fmt(a.last_seen), computerStatus(a), "blue") +
      details([["Platform", platforms[a.platform]], ["Desktop mode", desktopModes[a.poll_mode]?.[0] || "Not reported"]]) +
      (admin() ? managedSummary(a) + pairing(a, false) : ""),
  );
}

export { agentDetail, desktopApps, refreshManualStatus };
