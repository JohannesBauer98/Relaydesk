import { session } from "../../core/state.js";
import { orgAdmin } from "../../core/permissions.js";
import { btn, row, tag } from "../../components/markup.js";
import { fmt } from "../../core/selectors.js";

const initialWorkspace = () => (session.me.workspace_id ?? 1) === 1;
const mailboxFor = (f) =>
  session.state.mailboxes.find((m) => m.id === f.email?.mailbox);
const readyBoxes = () => session.state.mailboxes.filter((m) => m.checked_at);
const providerName = (m) =>
  m.provider === "graph" ? "Microsoft Graph" : "IMAP";
function mailSummary() {
  if (!initialWorkspace())
    return "Email triggers are available only in the initial workspace.";
  if (session.state.mailboxes.length)
    return "Waiting for a successful inbox check. See Settings.";
  return (
    session.state.mail_error ||
    (orgAdmin()
      ? "Connect a mailbox in Settings."
      : "Ask an organization administrator to connect a mailbox.")
  );
}
function mailboxStatus() {
  const { mailboxes, mail_revision, mail_error } = session.state;
  if (!initialWorkspace()) return row("mail", "Mailbox connections", mailSummary());
  const manage = orgAdmin() && mail_revision != null;
  const heading = row("mail", "Mailbox connections",
    (!mailboxes.length && mail_error) || (manage
      ? "Use Microsoft 365 or IMAP over TLS for email triggers."
      : "Organization administrators manage these connections."),
    manage ? btn("mailbox", "Connect mailbox", "plus") : "");
  return heading + mailboxes
    .map((m, index) =>
      row(
        "mail",
        m.label,
        m.error ||
          (m.checked_at ? "Last checked " + fmt(m.checked_at) : "Connecting…"),
        tag(providerName(m), m.error ? "red" : m.checked_at ? "green" : "gold") +
          (manage ? btn("mailbox:" + index, "Edit mailbox", "settings-2") : ""),
      ),
    )
    .join("");
}

export { initialWorkspace, mailSummary, mailboxFor, mailboxStatus, providerName, readyBoxes };
