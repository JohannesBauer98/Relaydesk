import { api } from "../../core/api.js";
import { $, dlg } from "../../components/dom.js";
import { esc, note, select } from "../../components/markup.js";
import { closeModal, form, modal, toast } from "../../components/modal.js";
import { sync } from "../../sync.js";

export async function ssoForm() {
  const saved = await api("/sso/settings");
  if (saved.locked) {
    modal("Single sign-on", note("Your deployment requires SSO. An operator must change this policy before editing the provider."));
    return;
  }
  const input = (name, label, max, placeholder = "", type = "text") =>
    `<label>${label}<input required type="${type}" name="${name}" maxlength="${max}"
      autocomplete="off" spellcheck="false" placeholder="${esc(placeholder)}"
      value="${esc(saved[name])}"></label>`;
  saved.redirect ||= location.origin + "/api/sso/callback";
  const custom = saved.mode === "custom";
  form(
    "Single sign-on",
    select("mode", "Sign-in options", [
      ["environment", "Use deployment settings"],
      ["custom", "Local accounts and SSO"],
      ["disabled", "Local accounts only"],
    ], saved.mode) +
    `<div id="provider-fields">
      ${input("label", "Provider name", 80)}
      ${input("issuer", "Issuer URL", 512, "https://login.microsoftonline.com/<tenant-id>/v2.0", "url")}
      <div class="provider-pair">
      ${input("client_id", "Client ID", 256)}
      <label>Client secret<input name="secret" type="password" maxlength="4096"
        autocomplete="new-password" ${custom ? 'placeholder="Blank keeps the saved secret"' : "required"}></label>
      </div>
      ${input("redirect", "Redirect URI", 512, "", "url")}
      <small>Register this exact address with your identity provider.</small>
      <div class="provider-pair">
      ${input("claim", "Required claim", 128)}
      ${input("required", "Required value", 256)}
      </div>
    </div>
    <small id="provider-help"></small>
    ${note("Saving signs out SSO users and resets group access. Local sign-in stays available.")}`,
    "Save changes",
    async data => {
      if (!data.secret) delete data.secret;
      await api("/sso/settings", { ...data, revision: saved.revision }, "PUT");
      closeModal();
      await sync(true);
      toast("Sign-in settings saved");
    },
  );
  const mode = $("dialog [name=mode]");
  const fields = $("#provider-fields");
  function update() {
    fields.hidden = mode.value !== "custom";
    for (const field of fields.querySelectorAll("input")) field.disabled = fields.hidden;
    $("#provider-help").textContent = fields.hidden
      ? (custom ? "Saving removes the provider and secret stored in Relaydesk. " : "") +
        (mode.value === "disabled" ? "SSO will be turned off." : "Use the provider configured on the server, if any.")
      : "Saving checks provider discovery. Test sign-in separately before inviting users.";
    dlg.querySelector("[type=submit]").disabled = fields.hidden && mode.value === saved.mode;
  }
  mode.onchange = update;
  update();
}
