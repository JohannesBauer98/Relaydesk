import { session } from "../../core/state.js";
import { closeModal, form, toast } from "../../components/modal.js";
import { esc, note, select } from "../../components/markup.js";
import { $, dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { sync } from "../../sync.js";

function openaiForm() {
  const { model, openai_revision, openai_configured, openai_key_suffix } = session.state;
  form(
    "OpenAI settings",
    `${openai_configured ? `<div class="between" id="openai-key-summary">
         <div><h3>API key</h3><small>•••• •••• ${esc(openai_key_suffix)}</small></div>
         <button type="button" id="replace-key">Replace key</button>
       </div>` : ""}
       <label id="key-field" ${openai_configured ? "hidden" : ""}>
         ${openai_configured ? "New API key" : "API key"}
         <input name="api_key" type="password" placeholder="sk-…" autocomplete="off"
           spellcheck="false" minlength="12" maxlength="512" required ${openai_configured ? "disabled" : ""}>
       </label>
       <div id="openai-model-picker">
         ${select("model", "Default model", [])}
         <button type="button" id="load-models">Load models</button>
       </div>
       <small role="status" id="model-status"></small>
       <small>Use a separate key for each workspace. Choose a model that supports computer use for new runs.</small>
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
  const picker = dlg.querySelector("[name=model]");
  const load = $("#load-models");
  const status = $("#model-status");
  const submit = dlg.querySelector("[type=submit]");
  const error = dlg.querySelector("[role=alert]");
  let request = 0;

  function resetModels(message) {
    request++;
    picker.replaceChildren(new Option(message, ""));
    picker.disabled = true;
    submit.disabled = true;
    load.disabled = false;
    status.textContent = "";
    error.textContent = "";
  }

  async function loadModels() {
    if (!input.disabled && !input.reportValidity()) return;
    resetModels("Loading models…");
    load.disabled = true;
    const id = request;
    try {
      const { models } = await api("/settings/openai/models",
        input.disabled ? {} : { api_key: input.value });
      if (id !== request || !picker.isConnected) return;
      if (!models.length) {
        resetModels("No models available for this key");
        return;
      }
      picker.replaceChildren(new Option("Select a model", ""),
        ...models.map(name => new Option(name, name)));
      if (models.includes(model)) picker.value = model;
      else if (model && input.disabled)
        status.textContent = `Current model ${model} is unavailable. Select another model.`;
      picker.disabled = false;
      submit.disabled = false;
      load.textContent = "Reload models";
    } catch (e) {
      if (id !== request || !picker.isConnected) return;
      resetModels("Models unavailable");
      error.textContent = e.message;
    } finally {
      if (id === request) load.disabled = false;
    }
  }

  function keyChanged() {
    load.textContent = "Load models";
    resetModels("Load models with your API key");
    if (input.disabled) loadModels();
  }

  input.oninput = keyChanged;
  load.onclick = loadModels;
  keyChanged();
  const toggle = $("#replace-key");
  if (toggle) toggle.onclick = () => {
    input.value = "";
    input.disabled = !input.disabled;
    $("#key-field").hidden = input.disabled;
    toggle.textContent = input.disabled ? "Replace key" : "Keep current key";
    keyChanged();
    if (!input.disabled) input.focus();
  };
}

export { openaiForm };
