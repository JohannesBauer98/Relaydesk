import { decideApproval } from "./approval.js";
import { form, modal } from "../../components/modal.js";
import { api, endpoint } from "../../core/api.js";
import { note, textBlock } from "../../components/markup.js";
import { done } from "../../commands.js";
import { view } from "../../core/state.js";
import { find } from "../../core/selectors.js";
import { details } from "../../components/list.js";
import { retryWorkflow } from "./retry.js";
import { lookupForm } from "./lookup.js";
import { reviewHelp } from "../../core/navigation.js";

function decideRun(a, k) {
  const cancel = a === "cancel";
  const title = cancel
    ? "Cancel run"
    : a === "approve"
      ? "Approve result"
      : "Reject result";
  return form(
    title,
    `<p>Run #${k}</p>` +
      note(
        cancel
          ? "The agent may have already performed some steps. Verify any partial changes on the target system."
          : reviewHelp,
      ),
    title,
    async () => {
      await api(
        `/runs/${k}/` + (cancel ? "cancel" : "review"),
        cancel ? {} : { approve: a === "approve" },
      );
      done(cancel ? "Cancellation requested" : "Decision recorded");
    },
  );
}

export const runsActions = {
  approvalPreview(id) {
    const path = endpoint("/runs/" + id + "/approval/preview");
    modal("Last screenshot · Run #" + id, `<p>Captured before the pause. The live desktop may have changed.</p>
      <img class="approval-preview" alt="Last screenshot before approval">`);
    const image = document.querySelector(".approval-preview");
    image.onerror = () => image.replaceWith("This preview is no longer available.");
    image.src = path;
  },
  approveAction: k => decideApproval(k, "approve"),
  rejectAction: k => decideApproval(k, "reject"),
  escalateAction: k => decideApproval(k, "escalate"),
  retryRun(id) {
    const run = find("runs", id) || view.outsideRun;
    const workflow = retryWorkflow(run);
    if (!workflow || run.id !== id) throw new Error("Refresh this run.");
    form(
      `Retry run #${id}?`,
      `<p>Start a new run from the beginning with the same workflow version and input. Run #${id} will stay in your history.</p>` +
        details([["Workflow", workflow.name + " · v" + run.workflow_version]]) +
        "<h3>Input</h3>" + textBlock(run.input) +
        note("Check the target computer first. Retrying can repeat completed actions and incur additional API costs."),
      "Retry run",
      async () => {
        const next = await api(`/runs/${id}/retry`, {});
        done(`Retry of #${id} · Run #${next.id}`, "runs/" + next.id);
      },
    );
  },
  lookup() {
    return lookupForm();
  },
  approve(k) {
    return decideRun("approve", k);
  },
  reject(k) {
    return decideRun("reject", k);
  },
  cancel(k) {
    return decideRun("cancel", k);
  },
};
