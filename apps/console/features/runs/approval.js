import { session, view } from "../../core/state.js";
import { find, fmt, nameOf } from "../../core/selectors.js";
import { approvalNotice, assignments, cleanupSummary } from "../../components/approval.js";
import { btn, esc, icon, note, tag, textBlock, tile } from "../../components/markup.js";
import { details } from "../../components/list.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { bindPreview, discardPreview, previewPanel } from "./preview.js";

function reviewers(r) {
  const { stage, rule } = r.approval;
  const keys = stage === 1 ? rule.reviewers : rule.recipients;
  return assignments(keys, find("workflows", r.workflow_id)?.approval_preview);
}

function execution(rule) {
  return rule.mode === "simulate" ? "Past simulation" : rule.mode === "desktop" ? "Past desktop task" : "Same desktop";
}

export function approvalFacts(r) {
  const g = r.approval;
  const manual = r.source === "manual";
  const requester = g.requester === session.me.id
    ? session.me.username + " (you)"
    : manual ? r.actor : "User #" + g.requester;
  return [
    ["Requested by", requester],
    ...(!manual && r.actor ? [["Triggered by", r.actor]] : []),
    [g.stage === 1 ? "Assigned reviewers" : "Escalated to", reviewers(r).names],
    ["Deadline", fmt(r.approval_until)],
    ["On timeout", g.stage === 1 && g.rule.on_timeout === "escalate"
      ? "Escalate once · " + g.rule.final_minutes + " min" : "Stop run"],
    ...(g.approved_by ? [["Approved by", g.approver]] : []),
    ...(g.cleanup ? [["Window cleanup", g.cleanup.state]] : []),
  ];
}

function context(r) {
  const g = r.approval;
  return [
    ["Request", `#${r.id} · Stage ${g.stage}`],
    ["Model", g.model],
    ["Desktop mode", [g.platform, g.mode].join(" · ")],
    ["App restrictions", g.apps?.length ? g.apps.join(", ") : "No reported allowlist"],
    ["Fingerprint", g.fingerprint],
  ];
}

export function approvalProgress(r) {
  const g = r.approval;
  const waiting = r.status === "awaiting_approval";
  const simulated = !!g.receipt;
  const finished = g.receipt || ["succeeded", "pending", "approved", "rejected"].includes(r.status);
  const errors = {
    action_rejected: "Rejected", approval_expired: "Expired", cancelled: "Cancelled",
    uncertain: "Check outcome", failed: "Failed",
  };
  const error = errors[g.cleanup?.outcome || r.status];
  const phase = (symbol, tone, name, state) =>
    `<li>${tile(symbol, tone)}<div><strong>${name}</strong><small>${esc(state)}</small></div></li>`;
  const decision = g.approved_by ? "Approved" : waiting
    ? reviewers(r).mine ? "Your decision" : g.stage === 2 ? "Escalated" : "Waiting"
    : error || "Closed";
  const end = finished ? simulated ? "Recorded" : "Completed"
    : waiting ? g.approved_by ? "Resuming" : "Paused" : !g.approved_by ? "Not started"
      : error || (r.status === "running" ? "Running" : "Queued");
  return `<ol class="approval-progress" aria-label="Run progress">
    ${phase("check", "green", "Preparation", "Completed")}
    ${phase(g.approved_by ? "check" : waiting ? "clock-3" : "x",
      g.approved_by ? "green" : waiting ? "gold" : "red", "Approval", decision)}
    ${phase(finished ? "check" : waiting ? "lock-keyhole" : error ? "ban" : "monitor",
      finished ? "green" : waiting ? "idle" : error ? "red" : "blue", simulated ? "Receipt" : "Continue workflow", end)}
  </ol>`;
}

function proposal(g) {
  const steps = [{ name: g.rule.action, instructions: g.rule.instructions }, ...(g.rule.steps || [])];
  const cleanup = cleanupSummary(g.rule);
  return `<h3>Preparation result</h3>${textBlock(g.proposal)}
    ${cleanup ? note(cleanup) : ""}
    <h3>After approval</h3><ol class="approved-steps">${steps.map(step =>
      `<li><strong>${esc(step.name)}</strong>${textBlock(step.instructions)}</li>`).join("")}</ol>`;
}

export function executionDetails(r) {
  return `<details class="approval-context"><summary>Execution details</summary>${details(context(r))}</details>`;
}

function sessionSummary(r) {
  const agent = find("agents", r.agent_id);
  const connected = agent?.online && agent?.enabled;
  const resuming = r.approval.approved_by;
  return `<div class="approval-session flex">
    <span class="${connected ? "connected" : "disconnected"}">${esc(nameOf("agents", r.agent_id))} ${connected ? "connected" : "disconnected"}</span>
    <span>${resuming ? icon("play") + "Resuming" : icon("pause") + "Paused"}</span>
    <span class="tag gold">${icon("clock-3")}<time id="approval-clock" datetime="${esc(r.approval_until)}">—</time> left</span>
  </div>`;
}

let clock;
export function bindApprovalReview() {
  clearInterval(clock);
  bindPreview();
  const target = document.getElementById("approval-clock");
  if (!target) return;
  const until = Date.parse(target.dateTime);
  if (!Number.isFinite(until)) return;
  const tick = () => {
    const seconds = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    const pad = n => String(n).padStart(2, "0");
    target.textContent = pad(Math.floor(seconds / 60)) + ":" + pad(seconds % 60);
    if (!seconds || !target.isConnected) clearInterval(clock);
    if (!seconds && target.isConnected) discardPreview(view.id);
  };
  clock = setInterval(tick, 1000);
  tick();
}

export function approvalDetail(r) {
  const g = r.approval;
  if (!g) return "";
  const actions = [];
  let message = "";
  const paused = r.status === "awaiting_approval";
  const assigned = reviewers(r);
  const canEscalate = g.stage === 1 && g.rule.on_timeout === "escalate" &&
    g.rule.escalators?.some(k => session.state.approval_keys?.includes(k));
  const canPreview = !g.approved_by && (assigned.mine || g.requester === session.me.id || canEscalate);
  if (paused && g.approved_by) {
    message = approvalNotice("Approved", "Waiting for the original agent to resume.", "green");
  } else if (paused) {
    if (assigned.mine) {
      actions.push(
        btn("rejectAction:" + r.id, "Reject", "x", "danger"),
        btn("approveAction:" + r.id, "Approve & continue", "check", "primary"),
      );
      if (g.requester === session.me.id)
        message = approvalNotice("You can approve your own request",
          "Check the preparation result and the steps that will run in this window.", "green");
    } else if (assigned.available) {
      message = approvalNotice("Waiting for " + assigned.names,
        "Only assigned reviewers can approve or reject at this stage.");
    } else {
      message = approvalNotice("No active reviewer at this stage",
        g.stage === 1 && g.rule.on_timeout === "escalate"
          ? "This request will escalate at the deadline."
          : "The run will stop at the deadline. Check reviewer access before starting another run.", "gold");
    }
    if (canEscalate)
      actions.unshift(btn("escalateAction:" + r.id, "Escalate now", "arrow-up-right"));
  } else if (g.cleanup) {
    const state = g.cleanup.state;
    const closed = state === "closed";
    const working = ["pending", "checking", "issued"].includes(state);
    message = approvalNotice(closed ? "Window closed" : working ? "Checking the window" : "Check the window",
      closed ? "The agent verified closure. The protected steps stayed blocked."
        : working ? "Only window cleanup is allowed. The protected steps are blocked."
        : "Closure was not confirmed. Inspect the desktop before starting another run.",
      closed ? "green" : "gold");
  } else if (g.receipt) {
    message = approvalNotice("Simulation receipt " + g.receipt, "No external action was sent.", "green");
  }
  const heading = `<h2>${icon("shield-check")}Required approval</h2>
    ${tag(execution(g.rule), "approval-mode", g.rule.mode === "simulate" ? "flask-conical" : "monitor")}`;
  if (!paused) return `<section class="approval-card">
    <div class="between">${heading}</div>${message}${proposal(g)}${executionDetails(r)}
  </section>`;

  return `<article class="approval-review">
    <div class="between"><div class="flex">${heading}</div>${sessionSummary(r)}</div>
    <div class="approval-comparison">
      ${canPreview ? previewPanel(r.id, nameOf("agents", r.agent_id)) : ""}
      <section class="approval-decision">
        ${message}${proposal(g)}
        ${actions.length ? `<div class="buttons">${actions.join("")}</div>` : ""}
      </section>
    </div>
  </article>`;
}

export function decideApproval(id, decision) {
  const r = find("runs", id) || view.outsideRun;
  if (!r?.approval || r.approval.approved_by || r.id !== id || r.status !== "awaiting_approval")
    throw new Error("Refresh this run.");
  const { fingerprint, stage, rule } = r.approval;
  const label = {
    approve: "Approve & continue",
    reject: "Reject action",
    escalate: "Escalate now",
  }[decision];
  form(
    label,
    proposal(r.approval) +
      "<h3>Input</h3>" + textBlock(r.input) +
      details([
        ["Execution", execution(rule)], ...approvalFacts(r),
        ["Computer", nameOf("agents", r.agent_id)], ...context(r),
      ]) +
      (decision === "reject"
        ? '<label>Reason for rejection<textarea name="reason" required maxlength="500"></textarea></label>'
        : note(
            decision === "escalate"
              ? "Close this request and start final review now."
              : "The agent will continue in this window. Check the target and all following steps before approving.",
          )),
    decision === "approve" ? "Confirm approval" : label,
    async (values) => {
      await api("/runs/" + id + "/approval", {
        decision, stage, fingerprint, reason: values.reason || "",
      });
      discardPreview(id);
      done("Decision recorded");
    },
  );
}
