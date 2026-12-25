# Support diagnostics

Open **Diagnostics** on the sign-in or connection failure screen or in the
console header. Copy the case ID and review the files before saving. For a
specific run, open its detail page first. Only users with the workspace
audit permission can include its projected outcomes. Before sign-in only
local browser events are available. Signing out clears that account's view.

In the desktop app use **Permissions → Diagnostics**. For headless systems,
run the appropriate command as the affected OS user. Use an existing private
destination outside the repository. Replace export with preview to inspect
the local contents without writing an archive.

```sh
python -m agent diagnostics export --output "$HOME"
python -m host diagnostics export --output "$HOME"
```

A report covers one machine or browser. Ask the operator for a separate report
if the server is remote. No automatic upload or external service is involved.
The ZIP is unencrypted and potentially linkable. Use a private support channel
and delete copies when the case is closed. Never send raw logs or configuration.

## Operator recovery

Run from the deployment checkout with the same Compose project and environment.
Docker access is required. This report can include technical events across
workspaces. Keep it restricted to authorized operators.

```sh
scripts/diagnostics --preview
scripts/diagnostics --output "$HOME"
```

When app is running the local command reads the dedicated diagnostics volume
through a fixed container command. If unavailable, it checks existing containers
and the last 8,000 stdout lines per application service. Only recognized event
fields and selected Docker state values survive. Database log bodies, full
container inspection, environment variables and health check output are excluded.
Collect before removing containers. Missing services and truncated history can
limit attribution. Docker access is never granted to the API.

## Investigate a case

1. Read summary.txt for the first issue, preceding successful phase, recurrence
   counts and a safe next step. A symptom alone cannot establish the root cause.
2. Check environment.json for the version and manifest.json for sources, gaps
   and retention limits. Review timeline.jsonl in UTC. The default window starts
   ten minutes before the latest warning or failure and ends five minutes after
   it or at export. Container status is a current observation. Sequence numbers
   are local to one process. Allow for clock differences across machines.
3. Match a request ID in **Audit log**. A network failure before a response can
   leave it unknown. Run aliases are local to one file. Inspect the target
   before repeating interrupted desktop actions.
4. Group cases by version, source, code and code location. Record the confirmed
   cause, fix and regression test in the ticket. Do not copy customer data.

## Operation and rollback

Rebuild the images and recreate services with Compose. No schema migration is
needed for diagnostics. The app and migration job share a dedicated writable
volume under /app/diagnostics. Local events use a bounded queue and rotate
at approximately 50 MiB per source or seven days during activity. The browser
retains 200 events in memory. Docker rotates three 10 MiB files per service
independently. Stored ZIP files are outside rotation. Each ZIP is limited to
5 MiB. The native failure marker retains one numeric exit code (255 for a
launch or protocol failure). The exporter ignores markers older than seven days.

Set RELAYDESK_DIAGNOSTICS=debug before starting a process for 15 minutes of
additional request timings. Remove the setting to avoid reactivation at restart.
Set it to off to disable the new Python event writer. The existing audit trail,
Docker service metadata and browser-local capture are independent.
To roll back, restore the previous build and Compose file, recreate the services
and remove only the detached diagnostics volume after the retention period.
Never remove the database or skills volumes as part of this rollback.

Each polling process creates a session marker in its private directory.
After a hard stop, the next permission check or polling start warns about
an unfinished session. Another process may still be running. Do not start
a second worker with the same registration. Inspect the machine first.
The environment records versions observed in the selected window separately
from the version of the exporter.
