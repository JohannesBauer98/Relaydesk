import { decideApproval } from "./approval.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { note } from "../../components/markup.js";
import { done } from "../../commands.js";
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
          ? "The worker may have already performed some steps. Verify any partial changes on the target system."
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
  approveAction: k => decideApproval(k, "approve"),
  rejectAction: k => decideApproval(k, "reject"),
  escalateAction: k => decideApproval(k, "escalate"),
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
