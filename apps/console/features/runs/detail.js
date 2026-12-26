import { retryWorkflow } from "./retry.js";
import { approvalDetail, approvalFacts, approvalProgress, executionDetails } from "./approval.js";
import { permitted, canRun } from "../../core/permissions.js";
import { btn, link, note, tag, textBlock } from "../../components/markup.js";
import { view } from "../../core/state.js";
import { details, titlebar } from "../../components/list.js";
import { find, fmt, nameOf } from "../../core/selectors.js";
import { statusTag } from "../../components/status.js";
import { preparingRun } from "../computers/power.js";
import { reviewHelp } from "../../core/navigation.js";
import { eventPanel } from "../audit/events.js";
import { paintFailure } from "./failure.js";

function runDetail(r) {
  const workflowLabel = nameOf("workflows", r.workflow_id) + (r.workflow_version ? " · v" + r.workflow_version : "");
  const active = ["queued", "running", "awaiting_approval"].includes(r.status);
  const result = r.approval
    ? (["pending", "succeeded", "failed", "approved", "rejected"].includes(r.status) ? r.result : "")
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
      ? btn("retryRun:" + r.id, "Retry run", "rotate-ccw")
      : "";
  const failed = r.status === "failed";
  const workflow = find("workflows", r.workflow_id)
    ? link("workflows/" + r.workflow_id, failed ? "View workflow" : "Workflow", "workflow", "bare")
    : tag("Deleted workflow");
  const paused = r.approval && r.status === "awaiting_approval";
  const content = failed
    ? `<div id="run-failure" aria-live="polite"></div>${approvalDetail(r)}
       ${result ? "<hr><h2>Result</h2>" + textBlock(result) : ""}`
    : `${preparingRun(r)}${paused ? "" : approvalDetail(r)}<div class="between"><h2>Input</h2>${workflow}</div>${textBlock(r.input)}
       ${paused ? executionDetails(r) : ""}
       ${r.approval && (!result || r.approval.receipt) ? "" : "<hr><h2>Result</h2>" + (result ? textBlock(result) : `<p>${active ? "Waiting for a result. This view updates automatically." : "No result received."}</p>`)}
       ${r.error ? `<h3 class="error">Error</h3>${textBlock(r.error)}` : ""}
       ${r.status === "pending" ? note(reviewHelp) : ""}
       ${r.status === "uncertain" ? note("Check the target system for changes before you retry. This job will not run again automatically.") : ""}`;
  const duration = Date.parse(r.finished_at) - Date.parse(r.started_at);
  return (
    titlebar(
      "Run #" + view.id,
      workflowLabel,
      (failed ? "" : statusTag(r.status)) +
        actions +
        (permitted("audit") ? link("audit/" + r.id, "Audit log", "scroll-text") : "") + retry,
      failed ? statusTag(r.status) : "",
    ) +
    (r.approval ? approvalProgress(r) : "") +
    `<section class="run run-detail${failed ? " failed-run" : r.approval ? " with-approval" : ""}">
 ${paused ? approvalDetail(r) : ""}<article>${content}</article>
 <article><h2>Run details</h2>${details([
   ["Source", r.retry_of ? "Retry of #" + r.retry_of : r.source],
   ...(r.approval ? approvalFacts(r) : [["Actor", r.actor]]),
   ["Computer", r.agent_id ? nameOf("agents", r.agent_id) : "Unassigned"],
   ["Created", fmt(r.created_at)],
   ["Started", fmt(r.started_at)],
   ["Finished", fmt(r.finished_at)],
   ...(failed && duration >= 0 ? [["Duration", Math.round(duration / 1000) + " s"]] : []),
   ["Estimated API cost", "—", "run-cost"],
 ])}${failed ? `<div class="between"><h3>Input</h3>${workflow}</div>${textBlock(r.input)}` : ""}</article></section>` +
    (failed ? '<section id="run-steps"></section>' : "") +
    eventPanel(r, failed ? rows => paintFailure(r, rows) : null)
  );
}

export { runDetail };
