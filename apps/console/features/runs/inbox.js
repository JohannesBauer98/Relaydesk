import { btn, esc, link, row, tag } from "../../components/markup.js";
import { assignments } from "../../components/approval.js";
import { statusTag } from "../../components/status.js";
import { empty, joined, list, titlebar } from "../../components/list.js";
import { pages } from "../../core/navigation.js";
import { permitted } from "../../core/permissions.js";
import { session } from "../../core/state.js";
import { find, fmt, nameOf, pendingRuns } from "../../core/selectors.js";

function pendingResult(run) {
  const context = [
    run.source,
    run.actor,
    run.agent_id ? nameOf("agents", run.agent_id) : "Unassigned",
    run.last_event,
    fmt(run.created_at),
  ];
  return row(
    "history",
    `#${run.id} · ${nameOf("workflows", run.workflow_id)}`,
    joined(context.filter(Boolean)),
    statusTag(run.status) + link("runs/" + run.id, permitted("review") ? "Review" : "Details"),
    "blue",
  );
}

function request(r, own) {
  const flow = find("workflows", r.workflow_id);
  const review = assignments(r.reviewers, flow?.approval_preview);
  const context = own && review.names ? "Assigned to " + review.names : "Requested by " + r.actor;
  const unavailable = r.reviewers?.length && !review.available;
  const label = unavailable ? tag("No active reviewer", "gold", "triangle-alert")
    : review.mine ? tag("Your decision", "blue", "shield-check")
    : !own ? tag("Escalation", "gold") : statusTag("awaiting_approval");
  return row(
    "shield-check", `#${r.id} · ${r.action}`,
    joined([nameOf("workflows", r.workflow_id), context]),
    `<div class="approval-deadline">${label}<small>Due ${esc(fmt(r.approval_until))}</small></div>` +
      link("runs/" + r.id, own ? "View run" : "Review action", "arrow-right", own ? "" : "primary"),
    unavailable ? "gold" : "",
  );
}

function recent() {
  const { recent_requests: closed = [], rejection_notices: notices = [] } = session.state;
  const rows = [...closed, ...notices.filter(n => !closed.some(r => r.id === n.id))];
  if (!rows.length) return "";
  return "<h2>Recently closed</h2>" + list(rows.map(r => {
    const status = r.status || "action_rejected";
    const rejected = status === "action_rejected";
    return row(rejected ? "ban" : "history", `#${r.id} · ${nameOf("workflows", r.workflow_id)}`,
      fmt(r.finished_at), statusTag(status) +
      link("runs/" + r.id, rejected ? "View reason" : "View run", "arrow-right"));
  }).join(""));
}

export function approvalsPage() {
  const { action_requests: actions = [], my_requests: mine = [], recent_requests = [], rejection_notices = [] } = session.state;
  const runs = pendingRuns();
  const tabs = [
    ["review", "To review", actions.length],
    ["mine", "My requests", mine.length],
    ["results", "Result reviews", runs.length],
  ];
  const route = location.hash.split("/")[1];
  const current = tabs.some(([key]) => key === route) ? route :
    actions.length ? "review" : mine.length ? "mine" : runs.length ? "results" :
    recent_requests.length || rejection_notices.length ? "mine" : "review";
  const bar = titlebar(pages.approvals[0], "Review assigned actions and track your own requests.",
    btn("lookup", "Find by ID", "search"));
  const navigation = `<div class="approval-tabs">${tabs.map(([key, title, size]) =>
    `<a href="#approvals/${key}" ${current === key ? 'aria-current="page"' : ""}>${title}<span>${size}${size === 100 ? "+" : ""}</span></a>`
  ).join("")}</div>`;
  let content;
  if (current === "results") {
    content = runs.length ? list(runs.map(pendingResult).join(""))
      : empty("inbox", "No pending results", "Completed work awaiting a result review will appear here.");
  } else if (current === "mine") {
    content = (mine.length ? list(mine.map(r => request(r, true)).join(""))
      : empty("send", "No open requests", "Your requests will appear here while they await a decision.")) + recent();
  } else {
    content = actions.length ? list(actions.map(r => request(r, false)).join(""))
      : empty("inbox", "Nothing for you to review", "You can track requests you started under My requests.");
  }
  return bar + navigation + `<section class="action-requests">${content}</section>`;
}
