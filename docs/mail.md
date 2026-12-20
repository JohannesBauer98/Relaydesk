# Email triggers

Choose an inbox and filter for each workflow. Multiple workflows can share an inbox. Relaydesk polls even when the target computer is offline. Delivery queues a run using the workflow's existing skill and computer pool. Configure one of the following providers on the **server**. Mail credentials are separate from sign-in credentials and never belong on an agent.

## Microsoft 365 via Microsoft Graph

Use the Microsoft public cloud and a single-tenant app registration dedicated to email. No interactive sign-in, user password or inbound notification endpoint is required.

1. In Microsoft Entra, register the reader application. Obtain the directory (tenant) ID, application (client) ID and a client secret **value**. Plan for rotation before expiry.
2. Restrict access to a dedicated trigger mailbox. Prefer Exchange Online [Application RBAC](https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac) with the **Application Mail.ReadBasic** role assigned to a recipient scope containing only this mailbox. Verify the app's effective scope, including a negative test against an unrelated mailbox. Tenant-wide Entra grants are additive and can defeat a scoped assignment.
3. For an isolated test tenant, the [Graph permission table](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0) lists **Mail.ReadBasic.All** as the least privileged application permission. This alternative requires admin consent and can read basic mail properties across the tenant. Setting a mailbox in Relaydesk selects the inbox to poll and does not limit the application's privileges.
4. Configure the following fields in the ignored server `.env` or inject them through your deployment secret manager. Use GUIDs for the tenant and client IDs. Use the mailbox's user principal name or stable object ID.

```dotenv
MAIL_PROVIDER=graph
MAIL_GRAPH_TENANT_ID=
MAIL_GRAPH_CLIENT_ID=
MAIL_GRAPH_CLIENT_SECRET=
MAIL_GRAPH_MAILBOX=triggers@example.org
```

The adapter uses the [client credentials flow](https://learn.microsoft.com/en-us/graph/auth-v2-service) and [Inbox message delta](https://learn.microsoft.com/en-us/graph/delta-query-messages) with a creation filter. It requests [immutable message IDs](https://learn.microsoft.com/en-us/graph/outlook-immutable-id), From, subject and received time, omitting bodies and attachments. It stores a continuation URL in PostgreSQL. Treat the cursor as private data. The initial request starts at the current time. The adapter processes one page per check, requesting up to 100 messages. Graph documents a 5,000-message limit for filtered delta queries. Use a low-volume mailbox and reconcile against the original system after a long outage.

## IMAP over TLS

Use this option with a server that supports password-based IMAP login over implicit TLS. Use Microsoft Graph for Microsoft 365. Prefer a dedicated account with read-only mailbox access and an app-specific password if supported. The container must trust the server certificate. Use the hostname without a URL scheme.

```dotenv
MAIL_PROVIDER=imap
MAIL_IMAP_HOST=mail.example.org
MAIL_IMAP_PORT=993
MAIL_IMAP_USERNAME=triggers@example.org
MAIL_IMAP_PASSWORD=
```

The reader selects INBOX read-only and records UIDVALIDITY and UIDNEXT on its first successful connection. Each subsequent poll fetches at most 100 UID positions, requesting only internal delivery time and the From and Subject headers via BODY.PEEK. It leaves the read flag unchanged. See [IMAP semantics](https://datatracker.ietf.org/doc/html/rfc9051) and [Python imaplib](https://docs.python.org/3/library/imaplib.html). Moved or deleted messages may disappear before the next check.

## Multiple inboxes

The existing provider variables still work. Set `MAIL_LABEL` to a recognizable display name. To add more inboxes or configure all accounts together, set `MAIL_ACCOUNTS` in the protected server .env file to a single-line JSON array. Use the same keys as above without the `MAIL_` prefix and supply all values as strings. Each object has independent credentials. Never commit this file.

```dotenv
MAIL_ACCOUNTS='[{"LABEL":"Finance","PROVIDER":"imap","IMAP_HOST":"imap.example.org","IMAP_USERNAME":"finance","IMAP_PASSWORD":"replace-me"},{"LABEL":"Support","PROVIDER":"imap","IMAP_HOST":"imap.example.org","IMAP_USERNAME":"support","IMAP_PASSWORD":"replace-me"}]'
```

Choose distinct labels visible to workspace members. Without a label the console shows the provider and a short identifier. Duplicate mailbox identities or invalid account entries block polling until corrected. Each inbox has a separate cursor and lease. Removing an account stops its polling and preserves its cursor. Reconnecting the same identity can deliver messages from the intervening period. Remove or pause affected rules first if you want to skip that backlog.

## Enable and test

1. Set the selected provider's configuration. Leave both `MAIL_PROVIDER` and `MAIL_ACCOUNTS` blank to stop polling. Keep the server clock synchronized. For a first installation or software upgrade, run `docker compose up --build -d --wait`. To apply only credential changes on an existing installation, run `docker compose up -d --no-deps --force-recreate app`.
2. Sign in as an admin. Under **Settings** check the mailbox status and wait for the first successful check. Historical messages are excluded. If you change the mailbox, review and save the rules again.
3. Open **Workflows**, choose a workflow and open **Triggers → Add email rule**. Select the mailbox. Enter a single exact sender address, optionally a subject substring such as `[weekly]`, and choose **Use a fixed value** or **Use the email subject**. Matching ignores case. Use fixed input for routine automation. Save the rule.
4. For a safe test, use an isolated workflow with its worker stopped. Arrange delivery of a new, non-sensitive message with the matching From and subject. Verify a single queued email run in **Runs**. A message from a different sender should not queue a run. Cancel the queued test if execution is unnecessary. When an eligible worker is online the task can start immediately and incur model charges.

**Sender addresses can be spoofed.** Restrict inbound delivery at the mail gateway and authenticate senders there. Keep automated skills low risk. Prefer a signed webhook for trusted system-to-system events. With subject input the normalized subject becomes run data visible to workspace members and may be sent to OpenAI or Google. Never include secrets. Empty or oversized input can be skipped. Google queries allow up to 300 characters, other inputs up to 2,000. Message bodies and attachments are not available as skill inputs.

## Operations and recovery

The shared reader normally checks every 60 seconds and waits about five seconds between backlog pages. Errors normally retry after 60 seconds. Microsoft throttling can extend the wait to one hour. A successful poll saves the cursor and queued runs in the same transaction. Deduplication uses the source mailbox and message identifier per workflow. Re-delivery as a new message can produce a new job. Rule changes and resuming a workflow set a new cut-off for eligible mail.

First check the provider configuration, mailbox permissions, TLS and service health. Look for mailbox errors under **Settings** and failure or recovery events in the audit log. If Graph expires a delta token or IMAP changes UIDVALIDITY, the reader stops advancing that cursor. Reconcile missed messages manually. After backing up the database, reset only the inbox cursor to establish a new baseline. Stop all app replicas during the reset. This intentionally skips messages already in the mailbox. Replace MAILBOX_ID below with the selected id from GET /api/state (mailboxes array).

```sh
docker compose stop app
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U relaydesk -d relaydesk \
  -c "UPDATE mail_feed SET cursor=NULL, next_at=now(), lease=NULL, checked_at=NULL WHERE mailbox='MAILBOX_ID'"
docker compose up -d --wait
```

Confirm the next successful check before testing with a new message.
