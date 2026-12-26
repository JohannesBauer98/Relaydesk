import { joined, onOff } from "../../components/list.js";
import { fmt } from "../../core/selectors.js";
import { admin, canRun } from "../../core/permissions.js";
import { btn, esc, icon, tag, textBlock } from "../../components/markup.js";
import { view } from "../../core/state.js";
import { initialWorkspace, mailSummary, mailboxFor, mailboxSummary, canConfigure } from "./mail.js";

function scheduleSummary(schedule, enabled) {
  if (!schedule) return "Start recurring runs in a chosen time zone.";
  const { cron, timezone, next_at } = schedule;
  if (!enabled) return joined([cron, timezone, "Paused"]);
  let next = "";
  if (next_at) {
    try {
      next = new Date(next_at).toLocaleString("en-GB", {
        timeZone: timezone,
        dateStyle: "medium",
        timeStyle: "short",
      });
    } catch {
      next = fmt(next_at) + " (browser time)";
    }
  }
  return joined([cron, timezone]) + (next ? " · Next run " + next : "");
}
function triggerSummary(f) {
  return joined(
    [
      "Manual",
      f.schedule && "Schedule",
      f.email && "Email",
      f.webhook && "Webhook",
    ].filter(Boolean),
  );
}
function triggerPanel(f) {
  const endpoint = `${location.origin}/api/hooks/${f.id}`;
  const draft = !f.id;
  const mailReady = canConfigure(f);
  const hookActions = draft ? controls("webhook", "webhook") : admin()
    ? `<div class="buttons">${f.webhook ? btn("rotatehook:" + view.id, "Rotate secret", "refresh-cw") + btn("hookoff:" + view.id, "Disable", "ban") : btn("hookon:" + view.id, "Enable webhook", "webhook")}</div>`
    : "";
  const box = mailboxFor(f);
  function controls(kind, label) {
    if (!admin() || (kind === "email" && !initialWorkspace())) return "";
    const active = f[kind];
    if (kind === "email" && !mailReady && !active)
      return "";
    if (draft) return `<div class="buttons">
      ${active && kind === "webhook" ? "" : `<button data-trigger="${kind}">${active ? "Edit" : "Add " + label}</button>`}
      ${active ? `<button data-trigger="${kind}" data-remove>Remove</button>` : ""}</div>`;
    const edit =
      kind === "email" && !mailReady
        ? ""
        : btn(
            kind + ":" + f.id,
            active ? "Edit" : "Add " + label,
            active ? "pencil" : "plus",
          );
    const remove = active
      ? btn("remove" + kind + ":" + f.id, "Remove", "trash-2", "bare")
      : "";
    return `<div class="buttons">${edit}${remove}</div>`;
  }
  const section = (
    i,
    title,
    description,
    actions = "",
    error = "",
    enabled = true,
    badge = "",
  ) =>
    `<section class="trigger"><h3 class="flex">${icon(i)}${esc(title)}${badge || onOff(enabled, draft && title !== "Manual" ? "Pending" : "Enabled", "Off")}</h3><p>${esc(description)}</p>${error ? '<p class="error">' + esc(error) + "</p>" : ""}${actions}</section>`;
  const email = f.email;
  const emailDesc = email
    ? joined([
        mailboxSummary(box, draft),
        "From " + email.sender,
        email.subject
          ? "Subject contains “" + email.subject + "”"
          : "Any subject",
        email.input_mode === "fixed" ? "Fixed input" : "Use subject as input",
      ])
    : mailSummary();
  return (
    (draft ? '<p class="trigger-intro">Triggers activate when you create the workflow. The webhook secret is shown once after creation.</p>'
      : '<p class="trigger-intro">Each trigger can start a run independently. Enable any combination.</p>') +
    [
      section(
        "play",
        "Manual",
        canRun()
          ? "Select Run to submit a job."
          : "Operators and admins can start a run.",
      ),
      section(
        "calendar-clock",
        "Schedule",
        scheduleSummary(f.schedule, draft || f.enabled),
        controls("schedule", "schedule"),
        f.schedule?.error,
        !!f.schedule,
      ),
      section(
        "mail",
        "Email",
        emailDesc,
        controls("email", "email rule"),
        email?.error ||
          (email && !box ? "Select a configured mailbox." : box?.error),
        !!email,
        email && !draft && (!box?.checked_at || box.error || email.error)
          ? (box && !box.error && !email.error ? tag("Checking", "gold") : tag("Check rule", "red"))
          : "",
      ),
      section(
        "webhook",
        "Signed webhook",
        f.webhook
          ? "Sign each request with a unique event ID. See scripts/trigger.py."
          : "Accept signed requests from another system.",
        (f.webhook && !draft ? textBlock(endpoint) : "") + hookActions,
        "",
        f.webhook,
      ),
    ].join("")
  );
}

export { triggerPanel, triggerSummary };
