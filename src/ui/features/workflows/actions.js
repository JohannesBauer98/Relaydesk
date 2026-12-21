import { form, modal } from "../../components/modal.js";
import { dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { find } from "../../core/selectors.js";
import { btn, note, textBlock } from "../../components/markup.js";
import { done } from "../../commands.js";
import { session } from "../../core/state.js";
import { triggerSummary } from "./triggers.js";
import { emailForm, removeTrigger, scheduleForm, updateHook } from "./forms.js";
import { launchForm } from "./launch.js";

export const workflowsActions = {
  editFlow(k) {
    location.hash = "workflows/" + k;
  },
  deleteFlow(k) {
    const f = find("workflows", k);
    form(
      "Delete “" + f.name + "”?",
      note(
        "This permanently removes the workflow and all its triggers. Past runs and audit records stay available.",
      ) + textBlock(triggerSummary(f)),
      "Delete workflow",
      async () => {
        await api("/workflows/" + k, {}, "DELETE");
        done("Workflow deleted", "workflows");
      },
    );
    dlg.querySelector('[type="submit"]').className = "delete-confirm";
    return;
  },
  flow() {
    if (!session.state.agents.some(a => a.enabled))
      return modal("Set up your workspace", note("Register an enabled computer first."),
        btn("agent", "Add computer", "plus", "primary"));
    location.hash = "workflows/new";
  },
  schedule(k) {
    return scheduleForm(find("workflows", k));
  },
  email(k) {
    return emailForm(find("workflows", k));
  },
  removeschedule(k) {
    return removeTrigger(find("workflows", k), "schedule");
  },
  removeemail(k) {
    return removeTrigger(find("workflows", k), "email");
  },
  hookon(k) {
    return updateHook(find("workflows", k), "hookon");
  },
  hookoff(k) {
    return updateHook(find("workflows", k), "hookoff");
  },
  rotatehook(k) {
    return updateHook(find("workflows", k), "rotatehook");
  },
  toggle(k) {
    const f = find("workflows", k);
    const title = f.enabled ? "Pause workflow" : "Resume workflow";
    return form(
      title,
      note(
        f.name +
          (f.enabled
            ? " will stop accepting new submissions and cancel queued jobs. Running jobs can still finish."
            : " will accept new submissions."),
      ),
      title,
      async () => {
        await api(`/workflows/${k}`, { enabled: !f.enabled }, "PATCH");
        done("Workflow updated");
      },
    );
  },
  launch(k) {
    return launchForm(find("workflows", k));
  },
};
