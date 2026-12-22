import { session, view } from "../../core/state.js";
import { find, fmt, nameOf } from "../../core/selectors.js";
import {
  btn,
  esc,
  link,
  note,
  row,
  textBlock,
} from "../../components/markup.js";
import { details, list } from "../../components/list.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";

export function approvalInbox() {
  const { action_requests: requests = [], rejection_notices: notices = [] } =
    session.state;
  const section = (title, rows) =>
    rows.length
      ? `<section class="action-requests"><h2>${title}</h2>` +
        list(rows.join("")) +
        "</section>"
      : "";
  const pending = section(
    "Before action",
    requests.map((r) =>
      row(
        "shield-check",
        `#${r.id} · ${r.action}`,
        `${nameOf("workflows", r.workflow_id)} · ${r.actor} · Due ${fmt(r.approval_until)}`,
        link("runs/" + r.id, "Review action"),
      ),
    ),
  );
  const rejected = section(
    "Your recently rejected requests",
    notices.map((r) =>
      row(
        "ban",
        `#${r.id} · ${nameOf("workflows", r.workflow_id)}`,
        fmt(r.finished_at),
        link("runs/" + r.id, "View reason"),
      ),
    ),
  );
  return (
    pending +
    rejected +
    (pending || rejected
      ? '<h2 class="action-requests">Result reviews</h2>'
      : "")
  );
}

function snapshot(r) {
  const g = r.approval,
    rule = g.rule;
  return (
    `<h3>${esc(rule.action)}</h3>` +
    details([
      [
        "Execution",
        rule.mode === "desktop" ? "Desktop task" : "Simulation only",
      ],
      ["Requested by", r.actor],
      ["Computer", nameOf("agents", r.agent_id)],
      ["Request", `#${r.id} · Stage ${g.stage}`],
      ["Deadline", fmt(r.approval_until)],
      [
        "On timeout",
        g.stage === 1 && rule.on_timeout === "escalate"
          ? "Escalate once · " + rule.final_minutes + " min"
          : "Stop run",
      ],
      ["Model", g.model],
      ["Desktop mode", [g.platform, g.mode].join(" · ")],
      [
        "App restrictions",
        g.apps?.length ? g.apps.join(", ") : "No reported allowlist",
      ],
      ...(g.approved_by ? [["Approved by", g.approver]] : []),
      ["Fingerprint", g.fingerprint],
    ]) +
    "<h3>Action details</h3>" +
    textBlock(rule.instructions) +
    "<h3>Preparation result</h3>" +
    textBlock(g.proposal)
  );
}

export function approvalDetail(r) {
  const g = r.approval;
  if (!g) return "";
  const actions = [];
  const keys = session.state.approval_keys || [];
  const matches = (ids) => ids.some((k) => keys.includes(k));
  const initial = g.stage === 1;
  const waiting = r.status === "awaiting_approval";
  if (waiting && session.me.id !== g.requester) {
    if (matches(initial ? g.rule.reviewers : g.rule.recipients)) {
      actions.push(
        btn("rejectAction:" + r.id, "Reject", "x"),
        btn("approveAction:" + r.id, "Approve action", "check", "primary"),
      );
    }
    if (initial && matches(g.rule.escalators))
      actions.push(
        btn("escalateAction:" + r.id, "Escalate now", "arrow-up-right"),
      );
  }
  return (
    "<hr><h2>Required approval</h2>" +
    snapshot(r) +
    (g.receipt
      ? note(
          "Simulation receipt " + g.receipt + " · No external action was sent.",
        )
      : "") +
    (waiting && !actions.length
      ? note("Waiting for an independent assigned reviewer.")
      : "") +
    `<div class="buttons">${actions.join("")}</div>`
  );
}

export function decideApproval(id, decision) {
  const r = find("runs", id) || view.outsideRun;
  if (!r?.approval || r.id !== id || r.status !== "awaiting_approval")
    throw new Error("Refresh this run.");
  const { fingerprint, stage, rule } = r.approval;
  const label = {
    approve: "Approve action",
    reject: "Reject action",
    escalate: "Escalate now",
  }[decision];
  form(
    label,
    snapshot(r) +
      "<h3>Input</h3>" +
      textBlock(r.input) +
      (decision === "reject"
        ? '<label>Reason<textarea name="reason" required maxlength="500"></textarea></label>'
        : note(
            decision === "escalate"
              ? "Close this request and start final review now."
              : rule.mode === "desktop"
                ? "This authorizes a desktop task, not individual clicks. Check the target before approving."
                : "This will record a simulated receipt only.",
          )),
    label,
    async (values) => {
      await api("/runs/" + id + "/approval", {
        decision,
        stage,
        fingerprint,
        reason: values.reason || "",
      });
      done("Decision recorded");
    },
  );
}
