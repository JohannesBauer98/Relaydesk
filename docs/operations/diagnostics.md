# Find and share Relaydesk logs

Relaydesk writes logs automatically. You can read the files even if sign-in
fails or the agent no longer starts. No additional application is required.

Each manual retry has its own run ID. Follow that ID in technical logs and use
the queue event’s `retry_of` field in audit history to locate the failed run.
Input stays out of both records.

## If you use the desktop agent

1. Note the approximate time, time zone and what you were trying to do. If an
   action was interrupted, check its result before repeating it.
2. Open the folder below as the OS user who ran the agent. Paste the path
   directly into the location field to open the hidden folder.

   | Platform | How to open the agent log folder |
   | --- | --- |
   | Windows | Press Win+R, enter `%USERPROFILE%\.relaydesk-diagnostics\agent` and press Enter. |
   | macOS | In Finder press Shift+Command+G, enter `~/.relaydesk-diagnostics/agent` and press Return. |
   | Linux | In Files press Ctrl+L, enter `~/.relaydesk-diagnostics/agent` and press Enter. |

3. Sort by modification time. Open the relevant `.jsonl` file in a text editor.
   Each line is one event. The file name begins with the UTC date for a new
   session. Look for WARN, ERROR or FATAL near the time of the issue. After
   a restart, check the file from just before the restart too.
4. Review the relevant lines before sharing. Send only the needed file or
   excerpt through your agreed private support channel. If several files are
   needed, select them and use your file manager's Compress or ZIP action.
   Include the time zone, app version and a short description separately.

The CLI uses the same folder. A native helper that fails before logging starts
may leave one numeric exit code in `.relaydesk-helper-failure` in your home
folder. Check its modification time. A code of 255 can indicate a launch or
protocol error. If no file exists, tell support when startup failed and which
OS you use. Do not send your entire home or configuration directory.

## If you operate the server

For an unexpected change to two-factor authentication, check **Settings → Organization** and match the request ID to `mfa.settings_updated` or `mfa.settings_failed` in the audit log. During a pause, `emergency_unavailable` counts all configured emergency accounts because local sign-in uses only a password. Keep passwords, setup keys and recovery codes out of support reports.

For a `BACKGROUND_FAILED` event during `poll_mail`, check **Workflows → Triggers → Email** for the affected inbox. Review `mail.failed` and `mail.recovered` in the audit log. Do not include mailbox credentials or messages in a support report.

From the checkout used for your deployment, use the same Compose project,
environment and Docker context as at startup. These commands do not require
a Relaydesk login. Run them with local Docker access.

```sh
docker compose ps -a
docker compose logs --since 30m --no-log-prefix app migrate
docker compose logs --since 30m --no-log-prefix db
```

Look at migrate first if app never started. For a live view use
`docker compose logs --follow --tail 50 app`. Stop following with Ctrl+C.
Logs remain available after a container stops until it is removed or rotated.
Collect evidence before recreating containers. If Docker itself is down,
wait until its daemon is available.

The structured files live in the diagnostics volume under
`/app/diagnostics/app` and `/app/diagnostics/migrate`. Both services mount it.
To inspect the files outside Docker, copy them into a new private directory.
The following shell example also works with a stopped app container.

```sh
report_dir="$(mktemp -d)"
docker compose cp app:/app/diagnostics/. "$report_dir/"
ls -lt "$report_dir/app" "$report_dir/migrate"
```

If only the migration container exists, substitute `migrate` for `app` before
the colon. Inspect the files locally and delete the copy after support is done.
The database service uses Docker's log driver. Its raw output can include
sensitive SQL. Never forward raw Docker logs, a database dump or environment files.

## Browser and host broker

- For UI-only errors open the browser's developer tools, choose Console and
  filter for `Relaydesk`. Reproduce the issue only if safe. The browser does
  not persist a separate Relaydesk log file. A page that fails to load at all
  may produce no application events. Check app logs on the server in that case.
- For the optional power broker open `~/.relaydesk-diagnostics/host` under
  its service account on the broker machine. On Windows use
  `%USERPROFILE%\.relaydesk-diagnostics\host`.

## Reading and protecting the logs

Timestamps use UTC. Match `request_id` across the browser, agent, server
and the existing Audit log when available. A timeout without a response may
have no request ID. The session field identifies a process, not a login token.
Check the last successful event and the first subsequent warning or error.
A missing STOP can indicate a running process or an abrupt termination.
DROPPED indicates incomplete logging. Verify the target before retrying a
run that reports LEASE_LOST.

If the server stops during initialization, check for `DB_UNAVAILABLE` or
`STARTUP_FAILED`. For a run, read the `run_event` field alongside the code.
For example, `RUN_EVENT` with `step` records an intermediate step. Only
`SUCCEEDED` with `succeeded` confirms the server committed that final status.

Structured events use predefined fields and omit passwords, tokens, message
bodies, screenshots and exception text. Treat them as confidential. They can
contain run IDs, request IDs, timestamps and version information. Server files
can span workspaces. Avoid sending unrelated records, full browser consoles,
cookies, network captures or screenshots. Nothing is uploaded automatically.

## Match an error to the audit history

For paused runs correlate the decision and the worker’s continuation by run ID. Successful continuation polls while waiting produce no per-poll log. A successful preview read writes `run.approval_preview` to the audit history. Never include screenshot bytes or payloads in diagnostics. The server holds up to 64 approval images or 48 MiB per process. Maintenance evicts closed requests. Restarting clears the cache. Images are excluded from PostgreSQL and its backups.

For window cleanup, correlate the `cleanup_requested`, `cleanup_checking` and `cleanup_issued` run events with `cleanup_closed`, `cleanup_skipped`, `cleanup_failed` or `cleanup_interrupted`. The comparison uses a short-lived image digest in the active run history. The digest is cleared with that history and never enters diagnostics or audit details. Inspect the desktop if closure is unconfirmed.

Technical logs help diagnose failures. PostgreSQL stores the separate
[Audit log](operations.md#audit-history) for accountability. Turning off or
rotating technical logs does not remove audit records. A user with audit
permission can search the relevant workspace for the full `X-Request-ID`
from an API response or the `request_id` from a technical event. For background
work, use the run ID and UTC time. Organization administrators can find
unscoped events such as failed sign-ins in the original workspace.

For failed desktop runs, use the [failure code](../integrations/openai.md#failure-codes)
in the terminal audit event. A technical `PROVIDER_OK` or HTTP 200 confirms
the response arrived. Validation can still fail, or the model can report a
blocker. Compare the attempt and terminal event with the same request ID.
Failure codes use the existing audit details column. They require no migration,
backfill or retention change. Deploy the console with the server. Rolling both
back leaves the additional fields readable in the event log.

During local sign-in, `REQUEST_OK` with status 401 and phase `login` means
the server requested a second factor. This intermediate response creates
no session or denial record. Invalid passwords and codes produce `AUTH_DENIED`.

A failed audit insert aborts the associated database transaction. This cannot
undo an external action already taken. Failure reporting uses a separate
transaction. During a database outage it can leave an `AUDIT_FAILED` record
in the technical logs if the writer is available. There is no automatic
backfill. Check database health, available disk space and permissions before
retrying. Never send an audit export as a routine support attachment.

## Retention and configuration

New Python events use a bounded queue. During activity the writer prunes files
older than seven days or beyond approximately 50 MiB per source. Docker rotates
three 10 MiB files per service independently. Copies you make and the single
native helper marker are outside this rotation.

Set `RELAYDESK_DIAGNOSTICS=debug` before process startup to include extra
request timings for 15 minutes. Remove the setting to avoid reactivation at
restart. Use `off` to disable the Python event writer. Browser developer
tools, native markers, Docker logs and the audit history are independent.

Back up PostgreSQL and rebuild and recreate Compose services. The migration
service adds a session column for audit read windows. For rollback leave that
column in place and restore the previous images
and Compose configuration. Retain the diagnostics volume until its contents
are no longer needed. Keep the database and skills volumes intact.
