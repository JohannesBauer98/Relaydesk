import { session } from "../core/state.js";
import { esc, icon } from "./markup.js";

export function assignments(keys, preview) {
  const people = preview?.contacts || session.state.approval_directory;
  const mine = session.state.approval_keys || [];
  const selected = (keys || []).map(key => {
    const person = people?.find(p => p.key === key);
    const assigned = mine.includes(key);
    const available = assigned || (person && person.available !== false);
    const name = person?.name || (assigned ? session.me.username : "Unavailable");
    return { available, assigned, label: name + (assigned ? " (you)" : person && !available ? " (inactive)" : "") };
  });
  return {
    names: selected.map(p => p.label).join(", "),
    mine: selected.some(p => p.assigned),
    available: selected.some(p => p.available),
  };
}

export function approvalNotice(title, description, kind = "", action = "") {
  const symbol = kind === "green" ? "circle-check" : kind === "gold" ? "triangle-alert" : "info";
  return `<div class="approval-notice ${kind}">${icon(symbol)}<div><strong>${esc(title)}</strong>
    <p>${esc(description)}</p>${action}</div></div>`;
}

export function cleanupSummary(rule) {
  const paths = [
    rule.close_on_rejection && "rejection",
    rule.close_on_timeout && (rule.on_timeout === "escalate" ? "final timeout" : "timeout"),
  ].filter(Boolean);
  return paths.length ? "Close the unchanged window opened by this run on " + paths.join(" or ") + "." : "";
}

export function routeCheck(rule, edit = "") {
  if (!rule) return { blocked: false, html: "" };
  if (rule.mode && rule.mode !== "continue")
    return { blocked: true, html: approvalNotice("Review this older workflow",
      "Replace its old approval with steps for the same desktop before running it.", "gold", edit) };
  const first = assignments(rule.reviewers, rule);
  const later = rule.on_timeout === "escalate" && assignments(rule.recipients, rule).available;
  if (!first.available) {
    return later
      ? { blocked: false, html: approvalNotice("Approval available after escalation",
          "No active first-stage reviewer. The next reviewers can decide after escalation.", "gold") }
      : { blocked: true, html: approvalNotice("No eligible reviewer",
          "Assign a person or group with active review access before starting a run.", "gold", edit) };
  }
  const title = first.mine ? "You can approve this run" : "Approval required";
  const notice = `${first.names} · ${rule.minutes} min · Same desktop reserved`;
  return { blocked: false, html: approvalNotice(title,
    [notice, cleanupSummary(rule)].filter(Boolean).join(". "), "green") };
}
