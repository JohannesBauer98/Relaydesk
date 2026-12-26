import { session } from "../../core/state.js";
import { orgAdmin } from "../../core/permissions.js";
import { esc, select } from "../../components/markup.js";
import { dlg } from "../../components/dom.js";
import { fmt } from "../../core/selectors.js";

export const initialWorkspace = () => (session.me.workspace_id ?? 1) === 1;
const canConnect = () => initialWorkspace() && orgAdmin() && session.state.mail_revision != null;
const sharedBoxes = () => session.state.mailboxes.filter(m => !m.workflow_id && m.checked_at);
const providerName = m => m.provider === "graph" ? "Microsoft Graph" : "IMAP";

export function mailboxFor(f) {
  if (!f.id && f.email?.connection) return f.email.connection;
  return session.state.mailboxes.find(m => m.id === f.email?.mailbox &&
    (!m.workflow_id || m.workflow_id === f.id));
}

export function canConfigure(f) {
  return canConnect() || sharedBoxes().length > 0 || !!mailboxFor(f)?.workflow_id;
}

export function mailSummary() {
  if (!initialWorkspace()) return "Email triggers are available only in the initial workspace.";
  if (canConnect()) return "Connect a mailbox for this workflow and match a sender and subject.";
  if (sharedBoxes().length) return "Choose an inbox and match a sender and subject.";
  return session.state.mail_error || "Ask an organization administrator to connect a mailbox here.";
}

export function mailboxSummary(box, draft) {
  if (!box) return "Mailbox unavailable";
  const connection = box.connection || box;
  const address = connection.graph_mailbox || connection.imap_username;
  const status = box.checked_at ? "Last checked " + fmt(box.checked_at) : "Connecting…";
  return [box.label, address !== box.label && address, providerName(box),
    !draft && !box.error && status].filter(Boolean).join(" · ");
}

export function mailboxFields(f) {
  const box = mailboxFor(f);
  const own = box?.workflow_id || f.email?.connection;
  const choices = own ? [] : sharedBoxes().map(m => [m.id, m.label + " · Shared · " + providerName(m)]);
  if (canConnect()) choices.unshift(["private", own ? "This workflow only" : "New for this workflow"]);
  else if (own) choices.push([box.id, box.label]);
  const picker = choices.length === 1
    ? `<input type="hidden" name="mailbox" value="${esc(choices[0][0])}"><h3>${esc(choices[0][1])}</h3>`
    : select("mailbox", "Mailbox", choices, own && canConnect() ? "private" : box?.id);
  return picker +
    '<div id="mail-connection"></div>';
}

export function bindMailbox(f) {
  const box = mailboxFor(f);
  const current = f.email?.connection || (box?.workflow_id && box.connection) || {};
  const field = (name, title, placeholder, max = 320) =>
    `<label>${title}<input required name="${name}" maxlength="${max}" spellcheck="false"
      autocomplete="off" placeholder="${placeholder}" value="${esc(current[name])}"></label>`;
  const choice = dlg.querySelector("[name=mailbox]");
  const root = dlg.querySelector("#mail-connection");
  choice.onchange = () => {
    root.replaceChildren();
    if (choice.value !== "private") return;
    root.innerHTML = '<div class="mail-pair">' + field("label", "Display name", "Finance", 100) +
      select("provider", "Provider", [["graph", "Microsoft 365 (Graph)"], ["imap", "IMAP over TLS"]], box?.provider) +
      '</div><div id="mail-fields"></div><small>Credentials are encrypted on the server. ' +
      (box?.workflow_id ? "Leave the secret blank to keep it. Enter it again if you change connection details." :
        "The first check skips existing messages.") + "</small><hr>";
    const provider = root.querySelector("[name=provider]");
    provider.onchange = () => {
      const graph = provider.value === "graph";
      root.querySelector("#mail-fields").innerHTML = (graph
        ? field("graph_mailbox", "Mailbox address or object ID", "finance@example.org") +
          '<div class="mail-pair">' + field("graph_tenant_id", "Tenant ID", "Directory GUID", 36) +
          field("graph_client_id", "Client ID", "Application GUID", 36) + "</div>"
        : '<div class="mail-pair">' + field("imap_host", "IMAP host", "imap.example.org", 253) +
          `<label>Port<input type="number" name="imap_port" required min="1" max="65535" value="${esc(current.imap_port || "993")}"></label></div>` +
          field("imap_username", "Username", "finance@example.org")) +
        `<label>${graph ? "Client secret" : "Password"}<input name="secret" type="password"
          autocomplete="new-password" maxlength="4096" ${box?.provider === provider.value && box.workflow_id ? "" : "required"}></label>`;
    };
    provider.onchange();
  };
  choice.onchange();
  return ({ mailbox, sender, subject, input_mode, input, ...connection }) => {
    if (mailbox !== "private") return { mailbox };
    if (!connection.secret) delete connection.secret;
    return { connection, ...(box?.workflow_id ?
      { mailbox: box.id, connection_revision: box.connection_revision } : {}) };
  };
}
