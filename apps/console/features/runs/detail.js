import { retryWorkflow } from "./retry.js";
import { approvalDetail } from "./approval.js";
import { permitted, canRun } from "../../core/permissions.js";
import { btn, link, note, tag, textBlock } from "../../components/markup.js";
import { view } from "../../core/state.js";
import { details, titlebar } from "../../components/list.js";
import { find, fmt, nameOf } from "../../core/selectors.js";
import { statusTag } from "../../components/status.js";
import { preparingRun } from "../computers/power.js";
import { reviewHelp } from "../../core/navigation.js";
import { eventPanel } from "../audit/events.js";

function runDetail(r) {
  const workflowLabel = nameOf("workflows", r.workflow_id) + (r.workflow_version ? " · v" + r.workflow_version : "");
  const active = ["queued", "running", "awaiting_approval"].includes(r.status);
  const result = r.approval
    ? r.approval.receipt || (["pending", "succeeded", "failed", "approved", "rejected"].includes(r.status) ? r.result : "")
    : r.result;
  const actions =
    active && canRun()
      ? btn("cancel:" + view.id, "Cancel run", "circle-stop")
      : r.status === "pending" && permitted("review")
        ? btn("reject:" + view.id, "Reject", "x") +
          btn("approve:" + view.id, "Approve", "check", "primary")
        : "";
  if (!("input" in r)) return titlebar("Run #" + r.id, workflowLabel, statusTag(r.status)) +
    note("Inputs and results require content access.") + eventPanel(r);
  const retry = r.retry_id
    ? link("runs/" + r.retry_id, "View retry #" + r.retry_id, "arrow-right")
    : retryWorkflow(r)
      ? btn("retryRun:" + r.id, "Retry run", "rotate-ccw", "primary")
      : "";
  return (
    titlebar(
      "Run #" + view.id,
      workflowLabel,
      statusTag(r.status) +
        actions +
        (permitted("audit") ? link("audit/" + r.id, "Audit log", "scroll-text") : "") + retry,
    ) +
    `<section class="run run-detail"><article>${preparingRun(r)}<div class="between"><h2>Input</h2>${find("workflows", r.workflow_id) ? link("workflows/" + r.workflow_id, "Workflow", "workflow", "bare") : tag("Deleted workflow")}</div>${textBlock(r.input)}
 ${approvalDetail(r)}<hr><h2>Result</h2>${result ? textBlock(result) : `<p>${active ? "Waiting for a result. This view updates automatically." : "No result received."}</p>`}
 ${r.error ? `<h3 class="error">Error</h3>${textBlock(r.error)}` : ""}
 ${r.status === "pending" ? note(reviewHelp) : ""}
 ${r.status === "uncertain" ? note("Check the target system for changes before you retry. This job will not run again automatically.") : ""}
 </article>
 <article><h2>Run details</h2>${details([
   ["Source", r.retry_of ? "Retry of #" + r.retry_of : r.source],
   ["Actor", r.actor],
   ["Computer", r.agent_id ? nameOf("agents", r.agent_id) : "Unassigned"],
   ["Created", fmt(r.created_at)],
   ["Started", fmt(r.started_at)],
   ["Finished", fmt(r.finished_at)],
   ["Estimated API cost", "—", "run-cost"],
 ])}</article></section>` +
    eventPanel(r)
  );
}

export { runDetail };
