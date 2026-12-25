import { $ } from "../../components/dom.js";
import { list } from "../../components/list.js";
import { btn, primary, row, tile } from "../../components/markup.js";
import { toast } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { admin } from "../../core/permissions.js";
import { session, view } from "../../core/state.js";

export function workspaceSettings() {
  const current = session.state.workspaces?.find(w => w.id === session.me.workspace_id);
  if (!current) return "";
  const editable = admin() && session.state.access;
  const rename = editable ? btn("renameWorkspace", "Rename", "pencil") : "";
  const content = editable && view.rename
    ? `<form class="row" id="workspace-rename" data-revision="${editable.workspace.revision}">${tile("workflow")}<div>
        <label>Workspace name<input id="workspace-name" maxlength="64" required aria-describedby="workspace-hint"></label>
        <small id="workspace-hint">All members will see the new name.</small>
        <p role="alert" class="error"></p>
        <div class="buttons">${btn("cancelRename", "Cancel")}${primary("Save changes")}</div>
      </div></form>`
    : row("workflow", current.name, "Current workspace", rename);
  return '<h2 class="group-title">Workspace</h2>' + list(content);
}

export function startRename(render) {
  const workspace = session.state.access?.workspace;
  if (!admin() || !workspace) return;
  view.rename = { ...workspace, value: workspace.name };
  render();
  $("#workspace-name").select();
}

export function cancelRename(render) {
  if (view.rename?.saving) return;
  view.rename = null;
  render();
  $('[data-action="renameWorkspace"]')?.focus();
}

export function bindRename(render) {
  const form = $("#workspace-rename");
  if (!form) return;
  const draft = view.rename;
  const input = $("#workspace-name");
  const save = form.querySelector('[type="submit"]');
  const cancel = form.querySelector('[type="button"]');
  const error = form.querySelector('[role="alert"]');
  function update() {
    const name = draft.value.trim();
    const stale = draft.revision !== session.state.access.workspace.revision;
    input.disabled = cancel.disabled = !!draft.saving;
    save.disabled = draft.saving || stale || !name || name === draft.name;
    if (stale) error.textContent = "Workspace changed. Cancel and reopen Rename to review the current name.";
    else error.textContent = name ? draft.error || "" : "Enter a workspace name.";
  }
  input.value = draft.value;
  update();
  input.oninput = () => {
    draft.value = input.value;
    draft.error = "";
    update();
  };
  form.onkeydown = e => {
    if (e.key === "Escape") cancelRename(render);
  };
  form.onsubmit = async e => {
    e.preventDefault();
    if (save.disabled) return;
    draft.saving = true;
    update();
    try {
      const result = await api(`/workspaces/${draft.id}/name`,
        { name: draft.value.trim(), revision: draft.revision }, "PUT");
      const current = session.state.workspaces.find(w => w.id === result.id);
      if (current && session.state.access.workspace.revision <= result.revision) {
        current.name = result.name;
        Object.assign(session.state.access.workspace, result);
      }
      if (view.rename === draft) {
        draft.saving = false;
        cancelRename(render);
      }
      toast("Workspace renamed");
      window.dispatchEvent(new Event("relaydesk:refresh"));
    } catch (err) {
      draft.saving = false;
      draft.error = err.message;
      if (view.rename === draft) {
        if (form.isConnected) update();
        else bindRename(render);
        $("#workspace-name")?.focus();
      }
    }
  };
}
