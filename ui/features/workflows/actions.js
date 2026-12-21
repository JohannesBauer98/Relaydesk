import { form } from "../../components/modal.js";
import { dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { find } from "../../core/selectors.js";
import { note, textBlock } from "../../components/markup.js";
import { done } from "../../commands.js";
import { flowForm } from "./editor.js";
import { triggerSummary } from "./triggers.js";
import { emailForm, removeTrigger, scheduleForm, updateHook } from "./forms.js";
import { launchForm } from "./launch.js";

export const workflowsActions = {
  manageApps(k) {
    flowForm(find("workflows", k));
    return dlg.querySelector("[name=access]").focus();
  },
  editFlow(k) {
    return flowForm(find("workflows", k));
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
    return flowForm();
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
