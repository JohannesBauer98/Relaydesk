import { session } from "../../core/state.js";
import { row, tag } from "../../components/markup.js";
import { fmt } from "../../core/selectors.js";

const mailboxFor = (f) =>
  session.state.mailboxes.find((m) => m.id === f.email?.mailbox);
const readyBoxes = () => session.state.mailboxes.filter((m) => m.checked_at);
const providerName = (m) =>
  m.provider === "graph" ? "Microsoft Graph" : "IMAP";
function mailSummary() {
  if (session.state.mailboxes.length)
    return "Waiting for a successful inbox check. See Settings.";
  return (
    session.state.mail_error ||
    "Set MAIL_PROVIDER or MAIL_ACCOUNTS on the server. See docs/integrations/mail.md."
  );
}
function mailboxStatus() {
  if (!session.state.mailboxes.length)
    return row("mail", "Mailbox connections", mailSummary());
  return session.state.mailboxes
    .map((m) =>
      row(
        "mail",
        m.label,
        m.error ||
          (m.checked_at ? "Last checked " + fmt(m.checked_at) : "Connecting…"),
        tag(providerName(m), m.error ? "red" : m.checked_at ? "green" : "gold"),
      ),
    )
    .join("");
}

export { mailSummary, mailboxFor, mailboxStatus, providerName, readyBoxes };
