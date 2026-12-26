# Email triggers

Choose an inbox and filter for each workflow. Multiple workflows can share an inbox. Relaydesk polls even when the target computer is offline. Delivery queues a run using the workflow's existing skill and computer pool. Email triggers are available only in the initial workspace (ID 1), even if it has been renamed. An organization admin who also administers that workspace can open **Settings → Mailbox connections → Connect mailbox** there. Enter a recognizable display name and choose a provider. Mail credentials are separate from sign-in credentials and never belong on an agent.

## Microsoft 365 via Microsoft Graph

Use the Microsoft public cloud and a single-tenant app registration dedicated to email. No interactive sign-in, user password or inbound notification endpoint is required.

1. In Microsoft Entra, register the reader application. Obtain the directory (tenant) ID, application (client) ID and a client secret **value**. Plan for rotation before expiry.
2. Restrict access to a dedicated trigger mailbox. Prefer Exchange Online [Application RBAC](https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac) with the **Application Mail.ReadBasic** role assigned to a recipient scope containing only this mailbox. Verify the app's effective scope, including a negative test against an unrelated mailbox. Tenant-wide Entra grants are additive and can defeat a scoped assignment.
3. For an isolated test tenant, the [Graph permission table](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0) lists **Mail.ReadBasic.All** as the least privileged application permission. This alternative requires admin consent and can read basic mail properties across the tenant. Setting a mailbox in Relaydesk selects the inbox to poll and does not limit the application's privileges.
4. Choose **Microsoft 365 (Graph)**. Enter the mailbox user principal name or stable object ID, tenant and client IDs as GUIDs, and the client secret value. Select **Connect mailbox**.

The adapter uses the [client credentials flow](https://learn.microsoft.com/en-us/graph/auth-v2-service) and [Inbox message delta](https://learn.microsoft.com/en-us/graph/delta-query-messages) with a creation filter. It requests [immutable message IDs](https://learn.microsoft.com/en-us/graph/outlook-immutable-id), From, subject and received time, omitting bodies and attachments. It stores a continuation URL in PostgreSQL. Treat the cursor as private data. The initial request starts at the current time. The adapter processes one page per check, requesting up to 100 messages. Graph documents a 5,000-message limit for filtered delta queries. Use a low-volume mailbox and reconcile against the original system after a long outage.

## IMAP over TLS

Use this option with a server that supports password-based IMAP login over implicit TLS. Use Microsoft Graph for Microsoft 365. Prefer a dedicated account with read-only mailbox access and an app-specific password if supported. The container must trust the server certificate. Use the hostname without a URL scheme.

Choose **IMAP over TLS**. Enter the IMAP host, port (usually 993), username and password. Select **Connect mailbox**.

The reader selects INBOX read-only and records UIDVALIDITY and UIDNEXT on its first successful connection. Each subsequent poll fetches at most 100 UID positions, requesting only internal delivery time and the From and Subject headers via BODY.PEEK. It leaves the read flag unchanged. See [IMAP semantics](https://datatracker.ietf.org/doc/html/rfc9051) and [Python imaplib](https://docs.python.org/3/library/imaplib.html). Moved or deleted messages may disappear before the next check.

## Multiple inboxes

Select **Connect mailbox** again for each additional inbox. Use distinct names that workspace members can recognize. Each inbox has a separate cursor and lease. Relaydesk rejects duplicate mailbox identities.

Use **Edit mailbox** to rename a connection or rotate its credentials. Leave the password or client secret empty to keep it when only renaming. Enter it again when changing connection details. Review and reassign workflow rules if the mailbox identity changes (Graph tenant or mailbox, IMAP host, port or username).

**Disconnect** stops polling and preserves the cursor and rules. Reconnecting the same identity can deliver messages from the intervening period. Remove or pause affected rules first if you want to skip that backlog. Disconnect all mailboxes to stop polling entirely.

## Upgrade and rollback

Back up PostgreSQL and the protected configuration before upgrading. Stop app replicas and run `make up` to apply the repeatable migration. Back up the matching `runtime.env` separately. The server uses its existing `OPENAI_STORAGE_KEY` to encrypt mailbox settings in PostgreSQL. Losing that key prevents recovery of saved credentials.

**Existing installations must reconnect their inboxes in Settings.** The app ignores all former `MAIL_*` environment variables and does not import them. Record the original mailbox identities and secure the credentials before upgrading. Polling stops until you reconnect each inbox. Use the same identity to resume from its stored cursor and preserve rule associations. Check for queued mail from the gap. After verifying successful checks, remove obsolete credentials from the environment. Future changes apply without a restart.

For rollback, stop replicas and restore the previous release, database backup and corresponding environment configuration together. Older releases read only environment settings. Reconcile any changes made since the backup before restarting polling.

## Enable and test

1. Keep the server clock synchronized. Connect the mailbox as described above.
2. Wait for **Last checked** in **Settings**. Saving validates the fields. The background reader verifies provider access and reports errors here. The first successful connection establishes a baseline that excludes historical messages.
3. Open **Workflows**, choose a workflow and open **Triggers → Add email rule**. Select the mailbox. Enter a single exact sender address, optionally a subject substring such as `[weekly]`, and choose **Use a fixed value** or **Use the email subject**. Matching ignores case. Use fixed input for routine automation. Save the rule.
4. For a safe test, use an isolated workflow with its worker stopped. Arrange delivery of a new, non-sensitive message with the matching From and subject. Verify a single queued email run in **Runs**. A message from a different sender should not queue a run. Cancel the queued test if execution is unnecessary. When an eligible worker is online the task can start immediately and incur model charges.

**Sender addresses can be spoofed.** Restrict inbound delivery at the mail gateway and authenticate senders there. Keep automated skills low risk. Prefer a signed webhook for trusted system-to-system events. With subject input the normalized subject becomes run data visible to workspace members and may be sent to OpenAI. Never include secrets. Empty or oversized input can be skipped. Inputs allow up to 2,000 characters. Message bodies and attachments are not available as skill inputs.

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
