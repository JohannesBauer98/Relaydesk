import { btn, esc, icon, note, tag } from "../../components/markup.js";
import { platforms } from "../../core/navigation.js";
import { admin } from "../../core/permissions.js";
import { dlg } from "../../components/dom.js";

const pathExamples = {
  linux: "/usr/bin/evince",
  macos: "/System/Applications/Preview.app",
  windows: "C:\\Program Files\\SumatraPDF\\SumatraPDF.exe",
};
function appName(path) {
  return path.split(/[\\/]/).pop().replace(/\.(app|exe)$/i, "");
}

function appRow(path, index) {
  const name = esc(appName(path) || path);
  const controls = index === undefined ? "" : `
    <button type="button" class="bare" data-edit="${index}" title="Edit path" aria-label="Edit ${name}">${icon("pencil")}</button>
    <button type="button" class="bare danger" data-remove="${index}" title="Remove from workflow" aria-label="Remove ${name}">${icon("trash-2")}</button>`;
  return `<div class="app-entry">
    <span class="app-initial" aria-hidden="true">${esc(Array.from(appName(path))[0])}</span>
    <div><strong>${name}</strong><code>${esc(path)}</code></div>${controls}
  </div>`;
}

function appGroup(os, paths, editable) {
  const add = editable && paths.length < 6
    ? `<button type="button" data-add aria-label="Add app for ${platforms[os]}">${icon("plus")}Add app</button>` : "";
  return `<section class="app-list" data-os="${os}">
    <div class="between"><strong>${platforms[os]} <span>${paths.length} / 6</span></strong>${add}</div>
    ${paths.map((path, i) => appRow(path, editable ? i : undefined)).join("") || "<small>Add at least one app for this platform.</small>"}
  </section>`;
}

function appSummary(f) {
  if (!f.app_paths) return note("App access follows the worker settings.");
  return `<hr><div class="between"><h3 class="flex">${icon("shield-check")} Allowed desktop apps</h3>
    ${admin() ? btn("manageApps:" + f.id, "Manage", "pencil") : ""}</div>
    ${Object.entries(f.app_paths).map(([os, paths]) => appGroup(os, paths, false)).join("")}`;
}

function appDialog(os, paths, index, removing, refresh) {
  const editor = document.createElement("dialog");
  editor.id = "app-dialog";
  editor.setAttribute("aria-labelledby", "app-title");
  const adding = index === undefined;
  const title = removing ? "Remove app?" : adding ? "Add app" : "Edit app";
  const path = paths[index] ?? "";
  editor.innerHTML = `<form>
    <div class="between"><h2 id="app-title">${title}</h2>${tag(platforms[os], "blue", "monitor")}</div>
    ${removing ? `${appRow(path)}<p>This removes access from this workflow only. The app stays installed on the computer.</p>` :
      `<label>${os === "macos" ? "App bundle path" : "Executable path"}
        <input name="path" required autofocus maxlength="1024" spellcheck="false" autocomplete="off" placeholder="${esc(pathExamples[os])}" value="${esc(path)}">
      </label>
      <small>Copy the full path from <code>--list-desktop-apps</code> on the target computer.</small>
      <p role="alert"></p>`}
    <hr><div class="buttons"><button type="button" ${removing ? "autofocus" : ""}>Cancel</button>
    <button type="submit" class="${removing ? "delete-confirm" : "primary"}">${removing ? "Remove app" : adding ? "Add app" : "Save path"}</button></div>
  </form>`;
  dlg.append(editor);
  lucide.createIcons();
  editor.onclose = () => editor.remove();
  editor.querySelector('[type=button]').onclick = () => editor.close();
  editor.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    if (removing) {
      paths.splice(index, 1);
    } else {
      const input = editor.querySelector("input");
      const value = input.value.trim();
      const win = os === "windows";
      const key = p => win ? p.toLowerCase() : p;
      const parts = win ? value.slice(3).split("\\") : value.slice(1).split("/");
      const valid = win ? /^[a-z]:\\[^<>:"/|?*]+\.exe$/i.test(value)
        : value.startsWith("/") && (os !== "macos" || value.endsWith(".app"));
      const error = editor.querySelector('[role=alert]');
      if (!valid || parts.some(p => !p || p === "." || p === ".." || p.trim() !== p || (win && p.endsWith(".")))) {
        error.textContent = "Enter a full local path such as " + pathExamples[os];
      } else if (paths.some((p, i) => i !== index && key(p) === key(value))) {
        error.textContent = "This app is already on the list.";
      } else {
        paths[index ?? paths.length] = value;
        error.textContent = "";
      }
      if (error.textContent) return input.focus();
    }
    editor.close();
    refresh();
    const group = dlg.querySelector(`[data-os="${os}"]`);
    (group.querySelector(`[data-edit="${index ?? paths.length - 1}"]`) || group.querySelector("button")).focus();
  };
  editor.showModal();
}

export { appDialog, appGroup, appName, appRow, appSummary, pathExamples };
