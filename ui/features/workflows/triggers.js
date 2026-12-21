import { joined, onOff } from "../../components/list.js";
import { fmt } from "../../core/selectors.js";
import { admin, canRun } from "../../core/permissions.js";
import { btn, esc, icon, link, textBlock } from "../../components/markup.js";
import { session } from "../../core/state.js";
import { mailSummary, mailboxFor, readyBoxes } from "./mail.js";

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
  const hookActions = admin()
    ? `<div class="buttons">${f.webhook ? btn("rotatehook:" + session.id, "Rotate secret", "refresh-cw") + btn("hookoff:" + session.id, "Disable", "ban") : btn("hookon:" + session.id, "Enable webhook", "webhook")}</div>`
    : "";
  const mailReady = readyBoxes().length > 0;
  const box = mailboxFor(f);
  function controls(kind, label) {
    if (!admin()) return "";
    const active = f[kind];
    if (kind === "email" && !mailReady && !active)
      return link("settings", "View settings", "settings-2");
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
  ) =>
    `<section class="trigger"><h3 class="flex">${icon(i)}${esc(title)}${onOff(enabled, "Enabled", "Off")}</h3><p>${esc(description)}</p>${error ? '<p class="error">' + esc(error) + "</p>" : ""}${actions}</section>`;
  const email = f.email;
  const emailDesc = email
    ? joined([
        box?.label || "Mailbox unavailable",
        "From " + email.sender,
        email.subject
          ? "Subject contains “" + email.subject + "”"
          : "Any subject",
        email.input_mode === "fixed" ? "Fixed input" : "Use subject as input",
      ])
    : mailReady
      ? "Choose an inbox and match a sender and subject."
      : mailSummary();
  return (
    '<p class="trigger-intro">Each trigger can start a run independently. Enable any combination.</p>' +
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
        scheduleSummary(f.schedule, f.enabled),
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
      ),
      section(
        "webhook",
        "Signed webhook",
        f.webhook
          ? "Sign each request with a unique event ID. See scripts/trigger.py."
          : "Accept signed requests from another system.",
        (f.webhook ? textBlock(endpoint) : "") + hookActions,
        "",
        f.webhook,
      ),
    ].join("")
  );
}

export { triggerPanel, triggerSummary };
