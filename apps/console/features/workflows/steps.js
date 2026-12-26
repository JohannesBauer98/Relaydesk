import { bindVersions } from "./versions.js";
import { approvalError, bindApproval } from "./approval.js";
import { bindTriggers, createWorkflow, newDraft } from "./creation.js";
import { find, retired } from "../../core/selectors.js";
import { view } from "../../core/state.js";
import { admin } from "../../core/permissions.js";
import { api } from "../../core/api.js";
import { closeModal, form, toast } from "../../components/modal.js";
import { esc } from "../../components/markup.js";

function snapshot(f) {
  const { name, agent_ids, app_paths, timeout, max_steps = 30, loop_detection = 3, require_approval } = f;
  const skill = find("skills", f.skill_id);
  const plan = skill?.plan ?? {
    steps: [{ name: skill?.name ?? "Computer Use", instructions: skill?.instructions ?? "" }],
    result: "",
  };
  return structuredClone({ name, agent_ids, app_paths, timeout, max_steps, loop_detection, require_approval, plan, approval: f.approval ?? null });
}

// A draft belongs to this route and session. Polls must never replace local edits.
export function draftFor(f) {
  if (!f) return view.editor ??= newDraft();
  const current = snapshot(f);
  const base = JSON.stringify([f.version, current]);
  if (!view.editor || (!view.editor.dirty && view.editor.base !== base)) {
    // Identical markup can still have handlers bound to the previous draft.
    view.lastMarkup = "";
    const restored = view.editor?.restored;
    view.editor = {
      base, version: f.version, data: current, dirty: false,
      restored: restored?.version === f.version && !f.enabled ? restored : null,
      selected: view.editor?.selected, mode: view.editor?.mode ?? "step",
    };
  }
  const editor = view.editor;
  editor.stale = editor.base !== base;
  editor.editable = admin() && !retired(find("skills", f.skill_id) ?? {});
  view.step = Math.min(view.step, editor.data.plan.steps.length + 1);
  return editor;
}

function editText(plan, apply) {
  const parts = plan.steps.map(s => s.instructions);
  // Pick a separator that is absent even in imported Markdown instructions.
  let divider = "---";
  while (parts.some(text => text.includes(divider))) divider += "-";
  const separator = "\n" + divider + "\n";
  form("Edit as text",
    `<label>Instructions<textarea name="text" rows="12" required>${esc(parts.join(separator))}</textarea></label>
    <small>Keep the ${divider} lines between actions. Add or remove actions on the canvas.</small>
    <label>Expected result (optional)<textarea name="result">${esc(plan.result)}</textarea></label>`,
    "Apply changes", ({ text, result }) => {
      const blocks = text.split(separator);
      if (blocks.length !== parts.length || blocks.some(b => !b.trim()))
        throw new Error("Keep one non-empty block for each action.");
      blocks.forEach((value, i) => { plan.steps[i].instructions = value; });
      plan.result = result;
      apply();
    });
}

export function bindWorkflow(render) {
  if (view.page === "workflows" && view.id && view.editor && admin()) bindVersions(view.editor, render);
  const root = document.querySelector(".editor");
  if (!root || !view.editor) return;
  const editor = view.editor;
  const { data, editable, creating } = editor;
  const { plan } = data;
  const { steps } = plan;
  const id = view.id;
  const panel = root.querySelector(".panel");
  const save = document.querySelector("#save-workflow");
  const update = () => {
    editor.dirty = true;
    view.lastMarkup = "";
    if (save) save.disabled = false;
    root.querySelector("#version-tab")?.setAttribute("disabled", "");
    root.querySelector(".version-comment")?.removeAttribute("hidden");
    root.querySelector(".draft-status").hidden = false;
    document.querySelector('[data-action^="launch:"]')?.setAttribute("disabled", "");
  };
  function show(index, mode = "step") {
    view.step = index;
    if (mode !== "settings") editor.selected = mode;
    editor.mode = mode;
    render();
    if (innerWidth <= 675) document.querySelector(".panel").scrollIntoView();
  }
  function change(index) {
    update();
    show(index);
  }
  function move(from, to) {
    if (from === to || from < 1 || to < 1 || to > steps.length) return;
    steps.splice(to - 1, 0, steps.splice(from - 1, 1)[0]);
    change(to);
  }
  root.querySelectorAll(".canvas > .node").forEach((node, index) => {
    node.onclick = () => show(index);
    if (!node.draggable) return;
    node.ondragstart = e => {
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("application/x-relaydesk-index", String(index));
    };
    node.ondragover = e => {
      e.preventDefault();
      node.classList.add("drop");
    };
    node.ondragleave = () => node.classList.remove("drop");
    node.ondrop = e => {
      e.preventDefault();
      node.classList.remove("drop");
      const from = Number(e.dataTransfer.getData("application/x-relaydesk-index"));
      if (Number.isInteger(from) && from <= steps.length) move(from, index);
    };
  });
  const bind = (selector, fn) => {
    const button = root.querySelector(selector);
    if (button) button.onclick = fn;
  };
  bind("#show-triggers", () => show(0));
  bind("#step-tab", () => show(view.step, editor.selected));
  bind("#settings-tab", () => show(view.step, "settings"));
  bind("#show-settings", () => show(view.step, "settings"));
  if (!editable || editor.saving || editor.mode === "history") return;
  bindApproval(root, editor, show, update);
  root.querySelectorAll("[data-insert]").forEach(button => {
    button.onclick = () => {
      const index = Number(button.dataset.insert);
      steps.splice(index, 0, { name: "New step", instructions: "" });
      change(index + 1);
      document.querySelector("#step-name").select();
    };
  });
  bind("#up", () => move(view.step, view.step - 1));
  bind("#down", () => move(view.step, view.step + 1));
  bind("#remove", () => {
    const index = view.step - 1;
    editor.removed = { index, step: steps.splice(index, 1)[0] };
    change(view.step);
  });
  bind("#undo", () => {
    if (steps.length >= 100) return toast("A workflow can have up to 100 actions.");
    const { index, step } = editor.removed;
    steps.splice(index, 0, step);
    delete editor.removed;
    change(index + 1);
  });
  bind("#discard", () => {
    if (creating) view.step = 1;
    view.editor = null;
    render();
  });
  panel.oninput = e => {
    const field = e.target;
    const step = steps[view.step - 1];
    if (field.name === "agent") {
      data.agent_ids = Array.from(panel.querySelectorAll("[name=agent]:checked"), el => Number(el.value));
      update();
      render();
      document.querySelector(`#pool [value="${field.value}"]`)?.focus({ preventScroll: true });
      return;
    }
    if (field.name === "require_approval") {
      data.require_approval = field.checked;
      update();
      render();
      return;
    }
    switch (field.id) {
      case "version-comment": editor.comment = field.value; return;
      case "step-name":
        step.name = field.value;
        root.querySelector(".selected .step-title").textContent = field.value || "Untitled step";
        break;
      case "instructions": step.instructions = field.value; break;
      case "result": plan.result = field.value; break;
      case "review":
        data.require_approval = field.checked;
        change(view.step);
        return;
      case "settings-name": data.name = field.value; break;
      case "duration": data.timeout = field.valueAsNumber; break;
      case "max-steps": data.max_steps = field.valueAsNumber; break;
      case "loop-detection": data.loop_detection = field.valueAsNumber; break;
      default: return;
    }
    update();
  };
  const apply = settings => {
    if (editor !== view.editor) throw new Error("Workflow changed. Reopen the editor.");
    closeModal();
    Object.assign(data, settings);
    update();
    render();
  };
  const toolbar = document.querySelector(".toolbar");
  const nameInput = toolbar.querySelector("#workflow-name");
  if (creating) {
    nameInput.oninput = () => {
      data.name = nameInput.value;
      update();
    };
    toolbar.querySelector("#cancel-workflow").onclick = () => { location.hash = "workflows"; };
    bindTriggers(root, data, apply);
  } else {
    document.querySelector("#edit-text").onclick = () => editText(plan, () => apply({}));
  }
  save.onclick = async () => {
    if (editor.saving) return;
    if (editor.stale) return toast("Workflow changed elsewhere. Discard this draft to reload.");
    if (!data.name.trim()) {
      if (!creating) show(view.step, "settings");
      (nameInput || document.querySelector("#settings-name")).focus();
      return toast("Enter a workflow name.");
    }
    const invalid = steps.findIndex(s => !s.name.trim() || !s.instructions.trim());
    if (invalid >= 0) {
      show(invalid + 1);
      return toast("Enter a name and instructions for this step.");
    }
    if (!data.agent_ids.length || data.agent_ids.some(id => !find("agents", id)?.enabled)) {
      show(view.step, "settings");
      return toast("Select at least one enabled computer and review the pool.");
    }
    if (!Number.isInteger(data.timeout) || data.timeout < 30 || data.timeout > 1800) {
      show(view.step, "settings");
      return toast("Timeout must be between 30 and 1800 seconds.");
    }
    if (!Number.isInteger(data.max_steps) || data.max_steps < 1 || data.max_steps > 200) {
      show(view.step, "settings");
      return toast("Max steps per run must be a whole number from 1 to 200.");
    }
    if (!Number.isInteger(data.loop_detection) || data.loop_detection < 0 || data.loop_detection > 200) {
      show(view.step, "settings");
      return toast("Loop detection must be a whole number from 0 to 200.");
    }
    const problem = approvalError(data.approval);
    if (problem) {
      show(steps.length + 1, "approval");
      return toast(problem);
    }
    const parts = steps.map(s => s.instructions.trim());
    if (plan.result?.trim()) parts.push(plan.result.trim());
    if ([...parts.join("\n\n")].length > 4000)
      return toast("Limit all instructions and the expected result to 4,000 characters.");
    editor.saving = true;
    root.inert = true;
    toolbar.inert = true;
    save.disabled = true;
    try {
      const { name, agent_ids, timeout, max_steps, loop_detection, require_approval } = data;
      const payload = { name, agent_ids, timeout, max_steps, loop_detection, require_approval, plan, approval: data.approval ?? null };
      if (editor.comment?.trim()) payload.comment = editor.comment.trim();
      if (editor.version) payload.expected_version = editor.version;
      if (creating) return await createWorkflow(editor, payload);
      await api("/workflows/" + id, payload, "PUT");
      if (view.editor === editor) {
        editor.dirty = false;
        delete editor.removed;
        delete editor.comment;
        toast("Workflow saved");
        window.dispatchEvent(new Event("relaydesk:refresh"));
      }
    } catch (error) {
      toast(error.message);
    } finally {
      editor.saving = false;
      root.inert = toolbar.inert = false;
      view.lastMarkup = "";
      if (view.editor === editor && location.hash === view.lastRoute) render();
    }
  };
}
