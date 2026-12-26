import { $ } from "../../components/dom.js";
import { details, joined } from "../../components/list.js";
import { esc, icon, tag } from "../../components/markup.js";
import { find } from "../../core/selectors.js";

const checkTarget = "Check the target app for changes. Retrying starts from the beginning and can repeat completed actions.";
const remedies = {
  HEADING_NOT_VISIBLE: ["Page heading not visible", "Check that the intended page has loaded and the main heading is visible. If it loads slowly, allow time for it to appear."],
  WINDOW_NOT_VERIFIED: ["Window ownership unconfirmed", "Check which window the run opened. Keep existing windows intact and verify that the workflow uses a fresh window."],
  SITE_NOT_VERIFIED: ["Site could not be verified", "Check the website address in the workflow and the address shown in the browser."],
  WARNING_VISIBLE: ["Warning in the target app", "Inspect the warning on the computer. Resolve it before continuing."],
  TARGET_NOT_VISIBLE: ["Required item not visible", "Check the active app and make sure the required item is visible on screen."],
  MODEL_BLOCKED: ["Model stopped the task", "Inspect the app for warnings or missing information. Check that the workflow explains how to verify completion."],
  MODEL_REFUSED: ["Model declined the task", "Review the workflow instructions and the requested action before running it again."],
  INVALID_RESULT: ["Invalid model result", "Check the target app and make sure the workflow requests a verifiable result beginning with RESULT:."],
  INVALID_DECISION: ["Invalid model response", "Check for changes in the app and review the model request in the event log."],
  INCOMPLETE_DECISION: ["Incomplete model response", checkTarget],
  STEP_LIMIT_REACHED: ["Workflow step limit reached", "Look for repeated actions in the timeline. Simplify the workflow or review its step limit."],
  APP_NOT_SELECTED: ["No app selected", "Check the computer’s approved apps and the app named in the workflow."],
  SAFETY_CHECK: ["Human review required", "Inspect the target app and the requested action before deciding whether to continue."],
  UNSUPPORTED_ACTION: ["Action rejected", "Review the workflow instructions and the computer’s permitted actions."],
  PROVIDER_TIMEOUT: ["OpenAI request timed out", "Check the target app and network connection before starting another run."],
  RATE_LIMIT: ["OpenAI rate limit reached", "Check API usage and limits. Wait before sending another request."],
  PROVIDER_FAILED: ["OpenAI request failed", "Review the request status below and check the connection and workspace model settings."],
  PREPARATION_CHANGED: ["Preparation context changed", "Review the workflow, requester permissions and assigned computer."],
  AGENT_FAILED: ["Computer reported an error", checkTarget],
};

const legacyError = "OpenAI could not confirm completion. Review the target app.";
const phases = { preparation: "Preparation", approved: "Approved action", execution: "Execution" };

function diagnose(run, rows) {
  const terminal = rows.findLast(e => ["run.model_failed", "run.failed"].includes(e.action));
  const model = terminal?.action === "run.model_failed";
  // A cancelled or superseded request can still produce a provider event.
  const provider = model && terminal.request_id
    ? rows.findLast(e => e.action === "openai.failed" && e.request_id === terminal.request_id)
    : null;
  const data = terminal?.details || {};
  const code = data.failure_code || provider?.details?.failure_code;
  const step = data.step || provider?.details?.step;
  const legacy = model && !code && run.error === legacyError;
  const [title, next] = Object.hasOwn(remedies, code)
    ? remedies[code]
    : [legacy ? "Completion could not be verified" : model ? "Model decision failed" : "Run failed", checkTarget];
  const reason = legacy
    ? "The model response contained no valid result or next action. The exact reason wasn’t recorded."
    : run.error || "No further reason was recorded.";
  return { terminal, provider, title, reason, next, step, code, model, phase: data.phase };
}

function summary(run, diagnosis) {
  const { terminal, provider, title, reason, next, step, code, model } = diagnosis;
  const d = provider?.details || {};
  const workflow = find("workflows", run.workflow_id);
  const sameVersion = run.workflow_version && workflow?.version === run.workflow_version;
  const gated = sameVersion && workflow.approval && model && run.error;
  const phase = diagnosis.phase || (run.approval?.approved_by ? "approved" : gated ? "preparation" : null);
  // Model decisions are not workflow nodes. Multiple tasks share one instruction
  // stream, so only identify the task when its name is unambiguous.
  const tasks = sameVersion && find("skills", workflow.skill_id)?.plan?.steps;
  const task = phase === "approved" ? run.approval?.rule?.action
    : tasks?.length === 1 ? tasks[0].name : null;
  const label = joined([
    Object.hasOwn(phases, phase) && phases[phase],
    "Computer use",
    step && (model ? "Step " : "After step ") + step,
  ].filter(Boolean));
  const fields = [
    ["Reason code", code],
    ["Model", d.model],
    ["HTTP status", d.http_status],
    ["Response time", d.duration_ms != null ? d.duration_ms + " ms" : null],
    ["Total tokens", d.total_tokens],
    ["Request ID", terminal?.request_id],
  ].filter(([, value]) => value != null);
  const effect = phase === "preparation"
    ? "Approval was never requested."
    : phase === "approved" ? "Approval was granted. Check the target for partial changes." : "";
  return `<div class="failure-context flex">${icon("circle-x")}${esc(label)}</div>
    <h2>${esc(title)}</h2><p>${esc(reason)}</p>
    ${task ? `<div class="failure-effect flex">${icon("workflow")}<span>${esc(task)}</span></div>` : ""}
    ${effect ? `<div class="failure-effect flex">${icon("shield-minus")}${effect}</div>` : ""}
    <hr><h3>Before retrying</h3><p>${esc(next)}</p>
    ${fields.length ? `<details><summary>View ${step && model ? "step " + esc(step) : "technical"} details</summary>
      ${d.http_status === 200 ? "<p>HTTP 200 confirms the API responded. It does not confirm that the task succeeded.</p>" : ""}
      ${details(fields)}</details>` : ""}`;
}

const completed = {
  screenshot: "Screenshot requested", click: "Click completed", double_click: "Double-click completed",
  type: "Text entered", keypress: "Keypress completed", move: "Pointer moved",
  scroll: "Scroll completed", wait: "Wait completed",
};

function stepTimeline(rows, diagnosis) {
  // A decision may include several actions. Only receipts confirm execution.
  const steps = new Map();
  let last;
  for (const event of rows) {
    const { step, kind, index } = event.details || {};
    if (!step || !event.action.startsWith("action.")) continue;
    if (!steps.has(step)) steps.set(step, new Map());
    const done = event.action === "action.completed";
    const failed = event.action === "action.failed";
    const label = done ? (Object.hasOwn(completed, kind) ? completed[kind] : "Action completed")
      : failed ? "Action failed" : "Action started without a completion receipt";
    const item = { event, label, color: done ? "green" : failed ? "red" : "gold" };
    steps.get(step).set(index, item);
    if (done) last = item;
  }
  if (diagnosis.model && diagnosis.step) {
    steps.set(diagnosis.step, new Map([[0, {
      event: diagnosis.terminal, label: diagnosis.title, color: "red",
    }]]));
  }
  if (!steps.size) return "";
  const groups = Array.from(steps, ([step, actions]) => {
    return Array.from(actions, ([index, item]) => {
      const { color, label, event } = item;
      const time = new Date(event.created_at).toLocaleTimeString("en-GB");
      const badge = item === last ? tag("Last confirmed action", "green")
        : color === "red" ? tag("Failed", "red") : "";
      return `<div class="receipt"><span class="${color}">${icon(color === "green" ? "check" : color === "red" ? "x" : "clock")}</span>
        <time>${esc(time)}</time><span>Step ${esc(step)}${actions.size > 1 ? "." + esc(index) : ""}</span>
        <strong>${esc(label)}</strong>${badge}</div>`;
    }).join("");
  });
  const earlier = groups.length > 3
    ? `<details><summary><span>Show all ${groups.length} steps</span><span>Show last 3 steps</span></summary>${groups.slice(0, -3).join("")}</details>` : "";
  return `<article><h2>Timeline</h2>${earlier}${groups.slice(-3).join("")}</article>`;
}

export function paintFailure(run, rows) {
  const diagnosis = diagnose(run, rows);
  for (const [id, markup] of [
    ["#run-failure", summary(run, diagnosis)],
    ["#run-steps", stepTimeline(rows, diagnosis)],
  ]) {
    const el = $(id);
    if (el.failureMarkup === markup) continue;
    el.failureMarkup = markup;
    const open = el.querySelector("details")?.open;
    el.innerHTML = markup;
    if (open && el.querySelector("details")) el.querySelector("details").open = true;
  }
  lucide.createIcons();
}
