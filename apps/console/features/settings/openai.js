import { session } from "../../core/state.js";
import { closeModal, form, toast } from "../../components/modal.js";
import { esc, note, select } from "../../components/markup.js";
import { $, dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { sync } from "../../sync.js";

function openaiForm() {
  const { model, openai_models, openai_revision, openai_configured, openai_key_suffix } = session.state;
  form(
    "OpenAI settings",
    select("model", "Default model", openai_models.map(m => [m, m]), model) +
      `<small>Use a separate API key for each workspace. The model applies to new runs in this workspace.</small>
       <hr>
       ${openai_configured ? `<div class="between">
         <div><h3>API key</h3><small>•••• •••• ${esc(openai_key_suffix)}</small></div>
         <button type="button" id="replace-key">Replace key</button>
       </div>` : ""}
       <label id="key-field" ${openai_configured ? "hidden" : ""}>
         ${openai_configured ? "New API key" : "API key"}
         <input name="api_key" type="password" placeholder="sk-…" autocomplete="off"
           spellcheck="false" minlength="12" maxlength="512" required ${openai_configured ? "disabled" : ""}>
       </label>
       ${note("Saving checks model access with OpenAI. Relaydesk encrypts your key on the server and never sends it to agents.")}`,
    "Save changes",
    async data => {
      const submit = dlg.querySelector("[type=submit]");
      submit.textContent = "Checking access…";
      try {
        await api("/settings/openai", { ...data, revision: openai_revision }, "PUT");
      } finally {
        submit.textContent = "Save changes";
      }
      closeModal();
      await sync(true);
      toast("OpenAI settings saved");
    },
  );
  const input = $("#key-field input");
  const toggle = $("#replace-key");
  if (toggle) toggle.onclick = () => {
    input.value = "";
    input.disabled = !input.disabled;
    $("#key-field").hidden = input.disabled;
    toggle.textContent = input.disabled ? "Replace key" : "Keep current key";
    if (!input.disabled) input.focus();
  };
}

export { openaiForm };
