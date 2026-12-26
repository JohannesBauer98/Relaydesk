import { esc, note, select, textBlock } from "../../components/markup.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { $, dlg } from "../../components/dom.js";
import { providerName, readyBoxes } from "./mail.js";
import { secret } from "../../components/secret.js";

function triggerInput(value = "") {
  return `<label class="trigger-input">Workflow input<textarea name="input" required maxlength="2000">${esc(value)}</textarea></label>`;
}
function triggerNotice() {
  return note(
    "Each run sends input and screenshots to OpenAI and can incur charges." +
      " Members with content access can see inputs and results.",
  );
}
function scheduleForm(f, stage) {
  const current = f.schedule;
  const presets = [
    ["0 9 * * 1-5", "Weekdays at 09:00"],
    ["0 9 * * *", "Daily at 09:00"],
    ["0 9 * * 1", "Mondays at 09:00"],
    ["0 * * * *", "Every hour"],
    ["custom", "Custom cron"],
  ];
  const cron = current?.cron || presets[0][0];
  const zone =
    current?.timezone ||
    Intl.DateTimeFormat().resolvedOptions().timeZone ||
    "UTC";
  const zones = [
    "UTC",
    ...(Intl.supportedValuesOf?.("timeZone") || [
      "Europe/Berlin",
      "America/New_York",
    ]),
  ];
  form(
    current ? "Edit schedule" : "Add schedule",
    `<p>${esc(f.name)}</p>` +
      select(
        "preset",
        "Repeat",
        presets,
        presets.some(([v]) => v === cron) ? cron : "custom",
      ) +
      `<label>Cron expression<input name="cron" spellcheck="false" maxlength="100" required value="${esc(cron)}"></label>
      <small>Minute, hour, day of month, month, day of week</small>
      <label>Time zone<input name="timezone" list="timezones" required maxlength="80" spellcheck="false" value="${esc(zone)}"></label>
      <datalist id="timezones">${zones.map((z) => `<option value="${esc(z)}"></option>`).join("")}</datalist>` +
      triggerInput(current?.input) +
      triggerNotice(),
    "Save schedule",
    async (d) => {
      if (!d.input.trim())
        throw new Error("Provide an input for each scheduled run.");
      const cron = d.cron.trim().replace(/\s+/g, " ");
      if (cron.split(" ").length !== 5)
        throw new Error("Use a five-field cron expression.");
      const payload = {
        enabled: true,
        cron,
        timezone: d.timezone.trim(),
        input: d.input.trim(),
      };
      if (stage) return stage(payload);
      await api(`/workflows/${f.id}/schedule`, payload);
      done("Schedule saved");
    },
  );
  const preset = dlg.querySelector("[name=preset]");
  const expression = dlg.querySelector("[name=cron]");
  preset.onchange = () => {
    if (preset.value === "custom") expression.focus();
    else expression.value = preset.value;
  };
  expression.oninput = () => {
    preset.value =
      presets.find(([v]) => v === expression.value)?.[0] || "custom";
  };
}
function emailForm(f, stage) {
  const boxes = readyBoxes();
  const rule = f.email;
  form(
    rule ? "Edit email rule" : "Add email rule",
    `<p>${esc(f.name)}</p>` +
      select(
        "mailbox",
        "Mailbox",
        [
          ["", "Choose a mailbox"],
          ...boxes.map((m) => [m.id, m.label + " · " + providerName(m)]),
        ],
        rule?.mailbox || (boxes.length === 1 ? boxes[0].id : ""),
      ) +
      `
    <label>Sender address<input name="sender" type="email" placeholder="reports@example.org" required maxlength="254" value="${esc(rule?.sender)}"></label>
    <small>Use one exact address. Sender matching alone cannot verify identity.</small>
    <label>Subject contains (optional)<input name="subject" maxlength="180" placeholder="Any subject" value="${esc(rule?.subject)}"></label>` +
      select(
        "input_mode",
        "Run input",
        [
          ["fixed", "Use a fixed value"],
          ["subject", "Use the email subject"],
        ],
        rule?.input_mode,
      ) +
      triggerInput(rule?.input) +
      '<p id="subject-warning">Treat the subject as untrusted input. Avoid messages containing sensitive information.</p>' +
      triggerNotice(),
    "Save email rule",
    async (d) => {
      const input = d.input_mode === "fixed" ? d.input.trim() : "";
      if (d.input_mode === "fixed" && !input)
        throw new Error("Provide a fixed input for matching emails.");
      const payload = {
        enabled: true,
        mailbox: d.mailbox,
        sender: d.sender.trim(),
        subject: d.subject.trim(),
        input_mode: d.input_mode,
        input,
      };
      if (stage) return stage(payload);
      await api(`/workflows/${f.id}/email`, payload);
      done("Email rule saved");
    },
  );
  const mode = dlg.querySelector("[name=input_mode]");
  mode.onchange = () => {
    const fixed = mode.value === "fixed";
    $(".trigger-input").hidden = !fixed;
    $(".trigger-input textarea").disabled = !fixed;
    $("#subject-warning").hidden = fixed;
  };
  mode.onchange();
}
function removeTrigger(f, kind) {
  const label = kind === "schedule" ? "schedule" : "email rule";
  form(
    "Remove " + label + "?",
    `<p>New runs will no longer start from this ${label} for ${esc(f.name)}.</p>`,
    "Remove " + label,
    async () => {
      await api(`/workflows/${f.id}/${kind}`, { enabled: false });
      done(kind === "schedule" ? "Schedule removed" : "Email rule removed");
    },
  );
}
function updateHook(f, action) {
  const enabled = action !== "hookoff";
  const title =
    action === "hookon"
      ? "Enable webhook"
      : enabled
        ? "Rotate secret"
        : "Disable webhook";
  const endpoint = `${location.origin}/api/hooks/${f.id}`;
  form(
    title,
    `<p>${esc(f.name)}</p>${textBlock(endpoint)}` +
      note(
        enabled
          ? "Anyone with this signing secret can submit jobs to this workflow. Enabling it replaces any existing secret."
          : "Existing clients will no longer be able to submit jobs with their signing secret.",
      ),
    title,
    async () => {
      const res = await api(`/workflows/${f.id}/webhook`, { enabled });
      if (enabled) showHook(f.id, res.secret);
      else done("Webhook disabled");
    },
  );
}

export function showHook(id, value, warning = "") {
  const endpoint = `${location.origin}/api/hooks/${id}`;
  secret("Webhook enabled", "Signing secret", value,
    warning + `<hr><h3>POST endpoint</h3>${textBlock(endpoint)}<p>Sign each request with a unique event ID. See scripts/trigger.py for a working example.</p>`);
}

export { emailForm, removeTrigger, scheduleForm, updateHook };
