import { session } from "../../core/state.js";
import { orgAdmin } from "../../core/permissions.js";
import { closeModal, form, toast } from "../../components/modal.js";
import { btn, esc, note, select } from "../../components/markup.js";
import { $ } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { sync } from "../../sync.js";

export function mailboxForm(index) {
  const { mailboxes, mail_revision: revision } = session.state;
  if (!orgAdmin() || revision == null) return;
  const box = mailboxes[index];
  if (!Number.isNaN(index) && !box) return;
  const current = box?.connection || {};
  const field = (name, title, placeholder, max = 320) =>
    `<label>${title}<input required name="${name}" maxlength="${max}" spellcheck="false"
      autocomplete="off" placeholder="${placeholder}" value="${esc(current[name])}"></label>`;

  async function save(connection) {
    await api("/settings/mail", { revision, id: box?.id, connection }, "PUT");
    closeModal();
    await sync(true);
    toast(connection ? "Mailbox saved. Waiting for the first check." : "Mailbox disconnected");
  }

  form(
    box ? "Edit mailbox" : "Connect mailbox",
    field("label", "Display name", "Finance", 100) +
      select("provider", "Provider", [["graph", "Microsoft 365 (Graph)"], ["imap", "IMAP over TLS"]], box?.provider) +
      `<div id="mail-fields"></div>` +
      (box ? `<small>Leave the secret blank to keep it. Changing connection details requires a new secret. If the mailbox identity changes, update its workflow rules.</small>` : "") +
      note("Relaydesk encrypts credentials on the server. Check connection status here after saving."),
    box ? "Save changes" : "Connect mailbox",
    data => {
      if (!data.secret) delete data.secret;
      return save(data);
    },
    box ? btn("disconnectMail", "Disconnect", "", "danger") : "",
  );
  const provider = $('dialog [name="provider"]');
  function fields() {
    const graph = provider.value === "graph";
    $("#mail-fields").innerHTML = (graph
      ? field("graph_mailbox", "Mailbox", "triggers@example.org or object ID") +
        field("graph_tenant_id", "Tenant ID", "Directory GUID", 36) +
        field("graph_client_id", "Client ID", "Application GUID", 36)
      : field("imap_host", "IMAP host", "imap.example.org", 253) +
        `<label>Port<input type="number" name="imap_port" required min="1" max="65535" value="${esc(current.imap_port || "993")}"></label>` +
        field("imap_username", "Username", "triggers@example.org")) +
      `<label>${graph ? "Client secret" : "Password"}<input name="secret" type="password"
        autocomplete="new-password" maxlength="4096" ${box?.provider === provider.value ? "" : "required"}></label>`;
  }
  provider.onchange = fields;
  fields();
  if (box) $('dialog [data-action="disconnectMail"]').onclick = () => {
    form("Disconnect mailbox?",
      note(`Polling for ${box.label} will stop. Email rules stay in place and may receive missed messages if you reconnect.`),
      "Disconnect", () => save(null));
  };
}
