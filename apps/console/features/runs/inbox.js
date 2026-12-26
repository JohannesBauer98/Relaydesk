import { approvalInbox } from "./approval.js";
import { btn, link, row } from "../../components/markup.js";
import { statusTag } from "../../components/status.js";
import { empty, joined, list, titlebar } from "../../components/list.js";
import { pages } from "../../core/navigation.js";
import { permitted } from "../../core/permissions.js";
import { fmt, nameOf, pendingRuns } from "../../core/selectors.js";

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

export function approvalsPage() {
  const runs = pendingRuns();
  const bar = titlebar(pages.approvals[0], "", btn("lookup", "Find by ID", "search"));
  const results = runs.length
    ? list(runs.map(pendingResult).join(""))
    : empty("inbox", "No pending results", "");
  return bar + approvalInbox() + results;
}
