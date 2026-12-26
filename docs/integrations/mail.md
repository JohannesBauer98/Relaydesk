# Email triggers

In the initial workspace (ID 1), open **Workflows → workflow name → Triggers → Add email rule**. Organization admins can connect an inbox here when creating or editing a workflow. Enter a recognizable display name and choose a provider. Mail credentials are separate from sign-in credentials and never belong on an agent. The server polls even when the target computer is offline.

## Microsoft 365 via Microsoft Graph

Use the Microsoft public cloud and a single-tenant app registration dedicated to email. No interactive sign-in, user password or inbound notification endpoint is required.

1. In Microsoft Entra, register the reader application. Obtain the directory (tenant) ID, application (client) ID and a client secret **value**. Plan for rotation before expiry.
2. Restrict access to a dedicated trigger mailbox. Prefer Exchange Online [Application RBAC](https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac) with the **Application Mail.ReadBasic** role assigned to a recipient scope containing only this mailbox. Verify the app's effective scope, including a negative test against an unrelated mailbox. Tenant-wide Entra grants are additive and can defeat a scoped assignment.
3. For an isolated test tenant, the [Graph permission table](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0) lists **Mail.ReadBasic.All** as the least privileged application permission. This alternative requires admin consent and can read basic mail properties across the tenant. Setting a mailbox in Relaydesk selects the inbox to poll and does not limit the application's privileges.
4. Choose **Microsoft 365 (Graph)**. Enter the mailbox user principal name or stable object ID, tenant and client IDs as GUIDs, and the client secret value.

The adapter uses the [client credentials flow](https://learn.microsoft.com/en-us/graph/auth-v2-service) and [Inbox message delta](https://learn.microsoft.com/en-us/graph/delta-query-messages) with a creation filter. It requests [immutable message IDs](https://learn.microsoft.com/en-us/graph/outlook-immutable-id), From, subject and received time, omitting bodies and attachments. It stores a continuation URL in PostgreSQL. Treat the cursor as private data. The initial request starts at the current time. The adapter processes one page per check, requesting up to 100 messages. Graph documents a 5,000-message limit for filtered delta queries. Use a low-volume mailbox and reconcile against the original system after a long outage.

## IMAP over TLS

Use this option with a server that supports password-based IMAP login over implicit TLS. Use Microsoft Graph for Microsoft 365. Prefer a dedicated account with read-only mailbox access and an app-specific password if supported. The container must trust the server certificate. Use the hostname without a URL scheme.

Choose **IMAP over TLS**. Enter the IMAP host, port (usually 993), username and password.

The reader selects INBOX read-only and records UIDVALIDITY and UIDNEXT on its first successful connection. Each subsequent poll fetches at most 100 UID positions, requesting only internal delivery time and the From and Subject headers via BODY.PEEK. It leaves the read flag unchanged. See [IMAP semantics](https://datatracker.ietf.org/doc/html/rfc9051) and [Python imaplib](https://docs.python.org/3/library/imaplib.html). Moved or deleted messages may disappear before the next check.

## Multiple inboxes

Configure each workflow separately. For example, connect finance@example.org to the invoice workflow and support@example.org to the ticket workflow. Each connection has its own credentials, cursor and polling lease. Connecting the same inbox twice causes two independent provider checks.

Use **Email → Edit** to change the filter, rotate credentials or switch providers. Leave the secret blank to retain it when the connection details stay the same. A new endpoint or principal requires a new secret. A change of mailbox identity starts a fresh baseline. **Remove** deletes this workflow's private connection, including credentials and cursor. Pause the workflow instead to keep the connection.

## Upgrade and rollback

Back up PostgreSQL and the protected configuration before upgrading. Stop app replicas and run `make up` to apply the repeatable migration. Back up the matching `runtime.env` separately. The server uses its existing `OPENAI_STORAGE_KEY` to encrypt mailbox settings in PostgreSQL. Losing that key prevents recovery of saved credentials.

Migration 015 adds optional ownership, encrypted credentials and a revision to the feed. Existing shared mailboxes keep their rules and cursors. They appear as **Shared** in the rule editor. To move one workflow to its own connection, edit its rule, select **New for this workflow** and enter credentials. Wait for the first check and reconcile messages received during the switch. Other rules continue using the shared connection. Shared feeds keep polling until an organization admin disconnects them through the [legacy API](../contract.md). Former environment-only settings are not imported.

For rollback, stop replicas and restore the previous release, database backup and corresponding environment configuration together. Reconcile changes since the backup before restarting polling.

## Enable and test

1. Keep the server clock synchronized. Fill in the connection details described above.
2. Enter one exact sender address and optionally a subject substring such as `[weekly]`. Matching ignores case. Choose **Use a fixed value** or **Use the email subject**. Prefer fixed input for routine automation. Select **Save email rule**. For a draft, finish creating the workflow.
3. Wait for **Last checked** under **Triggers → Email**. Saving validates the fields. The background reader verifies provider access and reports errors here. The first successful connection establishes a baseline that excludes historical messages.
4. For a safe test, use an isolated workflow with its worker stopped. Arrange delivery of a new, non-sensitive message with the matching From and subject. Verify a single queued email run in **Runs**. A message from a different sender should not queue a run. Cancel the queued test if execution is unnecessary. When an eligible worker is online the task can start immediately and incur model charges.

**Sender addresses can be spoofed.** Restrict inbound delivery at the mail gateway and authenticate senders there. Keep automated skills low risk. Prefer a signed webhook for trusted system-to-system events. With subject input the normalized subject becomes run data visible to workspace members and may be sent to OpenAI. Never include secrets. Empty or oversized input can be skipped. Inputs allow up to 2,000 characters. Message bodies and attachments are not available as skill inputs.

## Operations and recovery

The shared reader normally checks every 60 seconds and waits about five seconds between backlog pages. Errors normally retry after 60 seconds. Microsoft throttling can extend the wait to one hour. A successful poll saves the cursor and queued runs in the same transaction. Deduplication uses the source mailbox and message identifier per workflow. Re-delivery as a new message can produce a new job. Rule changes and resuming a workflow set a new cut-off for eligible mail.

First check the provider configuration, mailbox permissions, TLS and service health. Look for mailbox errors under **Triggers → Email** and failure or recovery events in the audit log. If Graph expires a delta token or IMAP changes UIDVALIDITY, the reader stops advancing that cursor. Reconcile missed messages manually. After backing up the database, reset only the inbox cursor to establish a new baseline. Stop all app replicas during the reset. This intentionally skips messages already in the mailbox. Replace MAILBOX_ID below with the selected id from GET /api/state (mailboxes array).

```sh
docker compose stop app
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U relaydesk -d relaydesk \
  -c "UPDATE mail_feed SET cursor=NULL, next_at=now(), lease=NULL, checked_at=NULL WHERE mailbox='MAILBOX_ID'"
docker compose up -d --wait
```

Confirm the next successful check before testing with a new message.
