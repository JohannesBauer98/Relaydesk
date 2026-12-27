# Operating Relaydesk

## Deployment boundary

Use one deployment per organizational trust boundary. The console, REST service and PostgreSQL queue live on an always-on server. The worker runs in a user session on a VM or physical computer. It opens outbound HTTPS requests. It has no listening port. Polling, assignment and audit writes use the same database. No Docker socket or hypervisor credentials are required.

```mermaid
flowchart LR
    Admin["Operator browser"] -->|HTTPS| Proxy["TLS proxy"]
    Sender["Webhook sender"] -->|HTTPS| Proxy
    Mac["macOS agent"] -->|HTTPS| Proxy
    Win["Windows agent"] -->|HTTPS| Proxy
    Linux["Linux X11 agent"] -->|HTTPS| Proxy
    Proxy -->|Loopback| API["Console and API"]
    API -->|Private network| DB[("PostgreSQL")]
    API --> AI["OpenAI API"]
    API --> Identity["OIDC issuer"]
    API --> Mail["Graph or IMAP"]
```

The diagram shows a networked pilot with a host reverse proxy. The identity provider and inbox are optional. The Compose stack is a single-host starting point. The database is a single point of failure. No uptime, throughput or compliance guarantee is implied. Provision machine images, sessions, application logins and licensing separately. Desktop workers cannot start a powered-off machine. Put the control plane on another host if the Mac must sleep.

## Before connecting business applications

- [ ] Use a dedicated hostname, trusted HTTPS certificate and private network access. Set `COOKIE_SECURE=true`. Keep PostgreSQL private. See the [reverse proxy example](#https-and-credentials).
- [ ] Use separate deployments for different organizations and dedicated workspaces and computers for teams. Each deployment supports one trusted issuer and [multiple monitored inboxes](../integrations/mail.md#multiple-inboxes). Each workflow can monitor one inbox.
- [ ] Give each execution session a distinct token, a low-privilege account and restricted network access. Never share an interactive desktop during automation.
- [ ] Agree which data may appear in screenshots, go to OpenAI, and persist in results, logs and backups. Set retention and spending limits.
- [ ] Test user revocation, expired leases, duplicate webhook delivery, recovery after a partial write and the actual business success criteria.
- [ ] Test backup restoration and representative load. Power management requires a separate host agent. The default deployment does not provide automatic failover, VM provisioning, login or MFA handling.

## HTTPS and credentials

Keep the published app port on 127.0.0.1. Terminate TLS on a trusted host reverse proxy. Restrict access to your private network or VPN. An example Caddyfile for Caddy running directly on the same host follows. Change the name and use a certificate trusted by every worker.

```
relaydesk.example.com {
    request_body {
        max_size 10MB
    }
    reverse_proxy 127.0.0.1:8787 {
        transport http {
            response_header_timeout 75s
        }
    }
}
```

Set `COOKIE_SECURE=true` in the deployment environment for every Compose invocation, recreate the app with `docker compose up -d --force-recreate --no-deps app`, and sign in through the HTTPS URL. Workers use the same origin. Do not mount the console under a subpath. Configure host validation, network allowlists and rate limits on the gateway, especially for login, webhook and step requests. Never log the body or authentication headers. Proxy timeouts must allow one model request. Do not publish PostgreSQL.

- Use a separate OpenAI project and restrict access and usage. Review screenshot transmission and data retention with the data owner. A self-hosted control plane still sends computer-use requests to OpenAI.
- Protect `.relaydesk/` and any optional `.env` file with OS access controls. Docker administrators can inspect environment variables. The short-lived migration service holds database owner credentials. The app uses a separate role without schema ownership or permission to edit audit events.
- Server sessions use a random HttpOnly SameSite cookie with an eight-hour lifetime. Passwords are hashed with Argon2id. Ten failed login attempts on a name may block that account until the five-minute window expires. To change your local password, select your username and choose **Change password**. Keep a second authorized administrator available.
- Rotate device tokens from Computers after stopping that worker. Revoke lost devices by disabling them. Changing the signing secret invalidates the previous one. Rotate the OpenAI key in [Settings](#openai-settings).
- Apply network egress controls at the OS or VM level. The foreground window checks reduce mistakes but are not a security sandbox. Never use a privileged session or authorize a general-purpose shell. Treat web content and model responses as untrusted. Keep a human at the point of any consequential decision in the target application.

## SSO and automation

For sign-in use [the OIDC deployment guide](../integrations/sso.md). For mailbox permissions, first synchronization and recovery see [email operations](../integrations/mail.md). Review the [schedule semantics](../features/workflows.md#recurring-schedule) before connecting workers. Each app process runs the scheduler. Workflow row locks serialize schedule changes and claims. Mail readers share a database lease. Their provider requests do not hold open database transactions. Use identical provider configuration on every replica. Keep clocks synchronized.

Before upgrading the workflow editor, back up PostgreSQL and stop all app replicas. Run `docker compose up --build -d --wait` with the new revision. Repeatable migrations preserve the original mailbox cursor, key future cursors by mailbox, and allow deleted workflows to retain run references while releasing names and skills. Check mailbox labels and trigger assignments before reconnecting workers. Older versions assume a single cursor and cannot filter deleted workflows. To roll back, restore the pre-upgrade backup and previous configuration together with the old revision.

The migration adds identity fields and an index to users, plus sso_logins, schedules, email_rules and mail_feed. Local accounts remain valid. No triggers are enabled on upgrade. To revert, stop submissions and workers, restore the previous backup into a clean database and run the previous app revision. Reconcile any post-backup business events before reconnecting workers.

## Compose configuration

Compose uses the defaults in [compose.yaml](../../compose.yaml). For custom settings,
supply variables through your deployment environment on every deployment.
Compose also reads an optional root `.env` file. Keep existing overrides when
upgrading, especially `COOKIE_SECURE`, SSO settings and `RELAYDESK_PORT`.

To change capacity, set positive integers and recreate the app.
`RELAYDESK_DB_POOL_SIZE` caps PostgreSQL connections per app process (default 16).
Budget for all replicas, migrations and administrative access before increasing it.
`RELAYDESK_INFERENCE_LIMIT` reserves one model slot per running or paused job (default 8).
Use the same limit on all app replicas sharing a database. Extra jobs stay queued
until a worker polls after a slot opens. Waiting in the queue does not consume
the workflow timeout. A run keeps its slot between model calls, including while
the desktop performs actions or waits for required approval. Size for provider limits and screenshot memory.
Drain running jobs before lowering the limit to avoid delays on existing leases.

## Queue, scale and recovery

PostgreSQL row locks with SKIP LOCKED arbitrate concurrent claims. A partial unique index reserves each desktop for one running or paused lease. A worker polls every three seconds while idle and sends a heartbeat every eight seconds during execution. Renewals expire after 30 seconds. A separate deadline caps execution. The worker stops when it detects loss of permission, focus, lease or deadline. Cancellation is cooperative. A click already in flight cannot be recalled.

Runs move from queued to running, then to succeeded or pending review, failed, cancelled or uncertain. The oldest 100 pending results appear in Approvals → Result reviews. A reviewer can approve or reject a pending result. [Required approval](../features/approvals.md) pauses a run in `awaiting_approval` after preparation and requires an assigned reviewer to approve before the same worker continues on its reserved desktop. Workflow creators and run requesters may review their own actions when assigned. Find actionable requests under Approvals → To review and track your own under My requests. Both phases share the workflow step budget (30 model decisions by default). A further request after exhausting that budget leaves the outcome uncertain. Inspect the target before retrying.

A crashed worker or ambiguous write requires reconciliation with the business system. A signed event key prevents duplicate delivery of one webhook within a workflow. It cannot provide exactly-once effects in an external UI. Use stable business references and independently verify the target before resubmission. Never run multiple native workers on a shared interactive desktop.

For capacity planning divide peak jobs/hour × mean occupied seconds by 3600 × target utilization and round up per compatible pool. At 100 jobs/hour, 180 seconds and 70% utilization, plan for eight desktops. This is an estimate, not a benchmark. Load-test with realistic traffic and measure queue age, p95 runtime, quota errors, per-run cost and uncertain outcomes. Thousands of workers, horizontally replicated APIs, automated failover and autoscaling have not been qualified. The default API process uses up to 16 DB connections. Inference uses a separate executor and releases database connections while awaiting the model.

## Audit history

For [optional window cleanup](../features/approvals.md#close-a-temporary-window),
`run.cleanup_requested`, `run.cleanup_checking` and `run.cleanup_issued`
track progress after rejection or final expiry. Check `run.cleanup_closed`,
`run.cleanup_skipped`, `run.cleanup_failed` or `run.cleanup_interrupted`
alongside the action receipts. Only a confirmed close records `closed`.
The original decision and rejection reason remain on the run.

The `run.approval_` events record requests, escalations, decisions, expiry and consumption. `run.approval_preview` records the reader, workspace, run and stage before returning the image. No image enters the audit log. Approval records the reviewer’s decision. Consumption means the original agent resumed the lease. Verify the result separately.

When organization MFA is available, local sign-in asks for an authenticator or recovery code only after a correct password for an enrolled account. The prompt leaves the failed-attempt count unchanged. A wrong password or invalid code records `login.failed`. Only completed sign-ins record `login` and create a session. The `mfa_skipped` flag identifies local sessions that skipped an enrolled factor during a pause.

Personal status reads record `access.mfa`. Organization policy changes record `mfa.settings_updated` with the administrator, enabled state, revision and counts of cancelled setups and revoked sessions. Failed administrator verification records `mfa.settings_failed`. Denied and conflicting requests also follow the standard request audit path. See [policy changes and rollback](../features/identity.md#organization-wide-two-factor-authentication).

For workflow email changes, `email.saved` records the workflow ID, input mode and whether the connection or secret changed. `email.removed` and `workflow.deleted` also cover removal of the associated private feed. Credentials and message contents stay out of these records.

Open **Runs** to search the entire history by run ID (for example, `#123`), workflow, computer or user. Combine status, source and date filters. Date ranges include today in your browser’s time zone. **Started** shows the creation time marked **Created** when a run has no start time. Select a column heading to sort, choose 10, 25, 50, 100 or 250 rows per page and use the page numbers to browse. Choose **Details** to inspect a run. The timeline orders receipts by database ID. Expand a row to compare UTC timestamps, actor, step and request ID. **OpenAI requests** isolates API attempts and their outcomes. Check **Refresh** for late results. A model decision can arrive after cancellation. Only an agent receipt indicates local execution. A successful click does not establish that the business system accepted a change. Reconcile missing receipts with that system before retrying.

For a failed run, start with the reason and **Before retrying**. Expand the details for the failure code and matching request. **Timeline** summarizes recent action receipts and the failed model decision. Expand earlier steps or use **Event log** to see every event. The step number counts model decisions across the run, including preparation and approved execution. A single workflow task can take several decisions. Check the last confirmed action and any missing receipts before repeating work. Older runs can show that completion was unconfirmed even when the specific reason was never recorded.

Check the target computer for partial changes before choosing **Retry run**. Confirm the input and workflow version. The new run starts from the beginning with fresh approvals and may incur additional API costs. The original stays in history. **View retry** opens its follow-up. If that run fails, retry from its own details. The button requires run and content permissions, retained input and the same enabled workflow version. The new run’s `run.queued` event records the initiating user and `retry_of` ID. Repeated submissions produce `run.duplicate`.

Administrators can open **Audit log** from a run or the navigation menu. Search by request ID or event text and choose an actor, outcome or time range. **Custom range** uses local time and excludes the end time. **More filters** reveals the event prefix and run, workflow and computer IDs. Results update automatically. Remove individual filters with **×** or choose **Clear all** to reset the view. Use **Older events** to page backward. **Export page** offers CSV and JSON for the displayed page of up to 200 events.

The scheduled [operator export](controls.md) commits an `audit.export` request before streaming the snapshot. An interrupted stream leaves that record in place. Check the command exit status and destination before relying on the copy. Cleanup records expired password resets and MFA enrollment windows by user ID without retaining the challenge values in audit details.

Explicit run, timeline, audit, export, membership and SSO settings reads generate access records. Agent package access records the requested platform and source flag before streaming. It cannot confirm delivery. State and run history polling each generate one access record per session and workspace per 15-minute window. Migration 014 adds `sessions.access_windows` for this purpose and keeps the previous timestamp for rollback. The first read after upgrade starts a fresh window.

Agent verification records compatibility without updating the heartbeat. Agent status changes, host connections and unavailable power targets produce events on transitions. Ordinary successful heartbeats do not generate individual audit rows. Static assets, health probes, ordinary identity refreshes and local interface interactions are outside the audit stream.

Upgrade the server and workers together after draining active runs and taking a backup. The normal migration adds columns and indexes and links existing numeric run targets. Allow time and free space for PostgreSQL to rewrite the audit table under lock. Older records lack new details. Workers predating action reporting cannot confirm individual actions. For rollback, drain jobs, restore the previous worker and app versions and leave the extra columns in place to preserve records. A database restore to a pre-upgrade backup loses subsequent events.

Each traced action adds two control-plane round trips. Monitor latency, database growth and disk space. There is no automatic audit expiry. The runtime cannot change or delete stored events.  Back up or export audit records to a separately controlled destination for stronger retention. Database owners can change the schema. Inputs and results persist in the DB until operators apply a retention policy. The API keeps the last [approval preview](diagnostics.md) temporarily in process memory. It never writes the image to PostgreSQL or backups. The desktop agent uses temporary files on macOS. Temporary model history is cleared on completion. Action types and redacted request metadata remain in the audit stream. Plan storage limits and review access to backups.

## Upgrade from v0.1.0 to v0.2.0

Rehearse the upgrade on an isolated copy first. The steps below cover the entire version change. The rollback notes for individual features apply only to those changes in isolation.

1. Stop submissions and prevent new trigger deliveries. Let active jobs finish, reconcile queued work and record which workflows should resume. Stop workers and all app replicas. [Back up PostgreSQL and configuration](#backup-restore-and-upgrades) and keep the v0.1.0 revision available.
2. Keep the existing credentials and Compose project name. Compare the defaults in [compose.yaml](../../compose.yaml) with your deployment settings. Preserve any existing `.env` overrides. Allow time and disk space for the [audit migration](#audit-history). From the v0.2.0 checkout run `python3 scripts/init.py` and back up the updated `.relaydesk/runtime.env` separately. Keep the legacy model and API key available for the [first import](#openai-settings). Run `docker compose up --build -d --wait`. Check `docker compose ps -a` for a successful migration and healthy services.
3. Before reconnecting workers, check accounts, audit history, skill exports, pools, mailbox cursors and trigger assignments. Review overdue schedules and queued runs. Verify the imported model and key suffix in Settings before removing the legacy variables as described below.
4. The migration pauses workflows using retired search skills and cancels their queued jobs. Review their audit entries. Create replacement Computer Use workflows and reassess the triggers, desktop permissions and API costs.
5. The server drops `agents.mode` and rejects browser claims. [Review former browser assignments](../contract.md#computer-registration-upgrade) before connecting any desktop worker. Upgrade workers and configure [desktop app restrictions](../contract.md#desktop-app-permissions). Reapprove apps locally before restarting. Existing workflow limits remain read-only. Reconnect approved workers and monitor the queue. Existing workers remain unlinked to power providers until an admin configures them.

**Rollback to v0.1.0** requires the pre-upgrade backup. The migration also removes `mail_feed.singleton` and changes how deleted workflows are stored. Switching images alone leaves the old server with an incompatible schema. Never send restricted jobs to the old server, which cannot enforce app permissions. Stop submissions, workers, brokers and the new app. Verify outstanding provider actions and preserve post-upgrade audit records. Restore the backup into a clean database with the old configuration, server and workers. Revoke restored credentials that were rotated or deleted after the backup. Reconcile later events before resuming work.

## OpenAI settings

Back up PostgreSQL and the protected configuration before upgrading. Drain jobs, stop the app and run `python3 scripts/init.py` before `docker compose up --build -d --wait` (or use `make up`). The initializer adds a random `OPENAI_STORAGE_KEY` to the protected runtime.env once. Back up the updated file separately from the database in encrypted storage. Restore the matching original file before starting a restored database. A different key cannot decrypt existing ciphertext and stops migration.

Migration 009 assigns the existing encrypted key, model and revision to the initial workspace (ID 1) only. Other workspaces start without a model or key. Reload open console tabs after upgrading. A workspace admin must set a distinct key in each workspace before enabling triggers or starting runs. A missing key blocks new runs and prevents existing runs from calling OpenAI. A unique keyed fingerprint prevents simultaneous reuse across workspaces. To roll back, stop the app and restore the pre-upgrade database and matching configuration with the previous release. Never run the old server against the new schema.

On a fresh installation only the initial workspace imports legacy `OPENAI_MODEL` and `OPENAI_API_KEY` without contacting OpenAI. Subsequent migrations preserve database values. Confirm the model and key suffix in Settings, remove the legacy variables from the deployment and recreate the migration container to clear its old environment. The app stores the key as [Fernet ciphertext](https://cryptography.io/en/latest/fernet/) in PostgreSQL. Protect the host and Docker daemon as well as backups. Anyone with both secrets and database access can decrypt the key.

Use **Settings → OpenAI → Edit settings → Replace key** to save a new project key before revoking the previous one. Model changes apply to newly queued computer runs. Each decision uses the latest key saved in the run’s workspace, including for previously queued runs. Ensure the new key can access their models or drain jobs first. No app restart is required. Audit events record model changes and whether the key changed.

## Backup, restore and upgrades

1. Stop external submissions, the app service and workers, verify no active jobs, and record the deployed Git revision. Use a protected destination outside the repository. Save `.relaydesk/` and any deployment overrides (including `.env` if present) separately in encrypted storage. Keep tokens out of support bundles.
2. Take a consistent logical backup. Set BACKUP_DIR to your own restricted directory first.

```sh
umask 077
docker compose exec -T db pg_dump -U relaydesk -Fc relaydesk > "${BACKUP_DIR:?}/relaydesk.dump"
```

3. Restore only into an isolated **new** deployment with an empty volume, no connected workers, and matching configuration and revision. Start just the database, load the dump, and run migrations to reapply runtime grants.

```sh
docker compose up -d --wait db
docker compose exec -T db pg_restore --exit-on-error -U relaydesk -d relaydesk --no-owner --no-acl < "${BACKUP_DIR:?}/relaydesk.dump"
docker compose exec -T db psql -U relaydesk -c 'DELETE FROM sessions; DELETE FROM sso_logins'
docker compose up --build -d --wait
```

4. Verify accounts and history. Starting the app can process overdue schedules and previously unseen email. Keep workers offline and the mail provider disabled until those triggers have been reviewed. Reconcile queued and interrupted work, rotate credentials as appropriate, then connect workers to only one deployment. Test restoration before relying on backups.
5. For upgrades back up first and test a separate copy. The migration service initializes the schema idempotently at startup. Repeatable migrations can still remove columns. See the [current upgrade procedure](#upgrade-to-v026) or the [v0.2.0 migration](#upgrade-from-v010-to-v020). To roll back a schema change restore the previous backup into a clean instance with the matching application revision.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Queued indefinitely | Verify a matching worker is polling, the device is enabled, and there is no local stop file. A stopped pool does not consume execution timeout. |
| Screen capture or input unavailable | Check permissions of the actual worker host, unlocked active session, app identifier and foreground window. |
| HTTP 401 on a webhook | Check clock skew, signature input bytes, event key and the active signing secret. |
| HTTP 409 when starting a task | Check workflow state and model configuration. |
| OpenAI failure or detected loop | Check the model, rate limits, focus and target screen. Inspect the result before deciding whether a new run is appropriate. |
| API unavailable | Inspect `docker compose ps -a` and `docker compose logs --tail=80 migrate app` locally. Keep diagnostic material private. |

## Workflow steps

Back up PostgreSQL and stop app replicas before upgrading. Run `docker compose up --build -d --wait`. The repeatable migration adds a nullable `skills.plan` JSONB column. Existing workflows still reference their original instructions. The editor initially shows those instructions as one action, including any paragraph breaks. Saving creates a workflow-owned record. Other workflows keep their previous instructions. The plan format itself requires no worker or broker changes. Follow the separate local app access upgrade when coming from a version with central grants.

To roll back, stop the new app and restore the previous image and pre-upgrade database together. Preserve a backup of newer edits first. Older consoles cannot maintain the relationship between the ordered plan and its exported text.

## Skill files

The app writes one [Agent Skills](https://agentskills.io/specification) file per skill in the dedicated Compose volume `skills`. For example, run `docker compose exec app cat /app/skills/skill-1/SKILL.md` to inspect skill 1. The directory and YAML name use a stable database ID so renaming a skill preserves its path. Supply a description explaining when to use the skill. If omitted, Relaydesk generates one from the display name. The Markdown body contains the instructions.

PostgreSQL is authoritative. Edit steps through the workflow editor. The legacy skills API manages only standalone instructions. Manual file edits are overwritten on restart. The app replaces each file atomically and rebuilds exports on startup, including after a database restore or an interruption between writing a file and committing the transaction. Restrict access to the volume like a database backup. Only the app needs write access (UID 10001). No scripts or external skill directories are loaded.

The normal upgrade adds a description column, grants the runtime role update and delete on skills, and exports existing rows at startup. For rollback, stop the new app, restore the previous Compose file and image, and revoke UPDATE and DELETE on skills from rd_app as the database owner. The extra column can remain. Keep the unused volume protected. Restore a pre-upgrade backup if you need to undo edits or deletions.

## Power management

An optional host agent can wake an approved computer or start a VM when work
arrives. The host must already be running. Under **Computers → Desktop agents**,
open **Edit → Power management** for the worker and link a target reported by
the host. Test a complete cycle with idle actions disabled before enabling
automatic shutdown. Starting a VM can incur charges.

![Power management linking Reports VM to a Parallels Desktop host](../assets/images/power-after.png)

Upgrade the control plane with the normal Compose build and migration, then upgrade workers before linking them. Back up PostgreSQL first. The migration adds hosts, power, indexes and nullable agent fields and is repeatable. Existing registrations remain unlinked. To roll back, drain jobs, stop all brokers, verify outstanding provider operations, unlink targets and deploy the previous code. The additional schema may remain unused. Restore the backup only if a full database rollback is required. Revoke tokens before retiring a broker.

Follow the setup guide in **Computers → Add host**. For an existing host, open **Host agents → Edit → More actions → Setup guide**. Set the broker up as a supervised service under a restricted account with the same provider context used for your checks. Do not assign multiple brokers to the same hardware. After boot, arrange for the worker to start in its dedicated session. Relaydesk does not enter OS credentials. See [readiness](../../apps/agent/README.md) for session and application checks.

A broker poll reconciles its inventory, confirmed operations and pending demand in PostgreSQL. Ready workers get priority. Limits apply per broker, including reported running and transitioning targets and pending starts. Unknown power states, other tenants and physical resource contention cannot be measured reliably through this limit. A host reports at most 100 targets. Use smaller inventories if CLI latency or service quotas require it. Each broker runs at most 12 provider tasks concurrently. No throughput guarantee has been established.

Power requests have a separate deadline. The run stays queued until claimed or cancelled. A failed or timed-out target will not repeatedly retry the same queued job. Inspect the provider, the worker and the run timeline. Another eligible machine can take the job. After verifying the outcome, cancel and resubmit or explicitly reconfigure the policy. Cancelling a job cannot retract a provider operation already sent. Inspect orphaned or manually started machines for ongoing charges.

Allow idle actions only on dedicated machines. The broker must acknowledge a Relaydesk start or resume. At least one job must have completed since that start, with no failed, cancelled or uncertain execution during ownership. There must be no active or queued work for that worker. The worker must still be online. Manual starts, lost ownership, host disconnection, policy replacement or token rotation can leave machines running. External activity between polls is not detectable. Disable automatic idle actions wherever people may be working. After an ambiguous stop, check the guest and provider before allowing more work.

## Upgrade to v0.2.1

Back up the database and configuration. Drain active work and stop agents. Rebuild the stack with `docker compose up --build -d --wait`. Migration 007 adds a nullable agent version column and a path_filter flag for legacy app restrictions and is safe to repeat. Rebuild each desktop app with its helper or reinstall the CLI from the same release. Existing credentials and local grants remain valid. Check Computers for the reported version, access and availability before resuming submissions.

From the matching source checkout, run `python3 scripts/release/sync.py --container "$(docker compose ps -q app)"` to compare the live server version and all four bundled source downloads against local files. This read-only check does not inspect private profiles or prebuilt packages. A missing version marker can indicate a pre-0.2.1 image.

For prebuilt packages, put `relaydesk.json` at the ZIP root with the exact server version and target as described in the [download instructions](agents.md#operator-provided-packages). Replace archives atomically in the trusted read-only mount. Missing or invalid metadata hides the prebuilt option. Check signing and provenance separately.

To roll back to v0.2.0, drain work again, restore the previous images, agent builds and packages, and restart the stack. The older server ignores both additional columns. Clear stale version reports with `UPDATE agents SET agent_version=NULL, path_filter=false;` as the schema owner before upgrading again after a rollback. A v0.2.0 server does not enforce version matching or explicit negative readiness on unlinked standalone agents.

## Upgrade to v0.2.2

From v0.2.1, back up PostgreSQL and configuration, drain work and stop agents. Use the same Compose project and configuration with the new release. Run `docker compose up --build -d --wait` and check `docker compose ps -a`. The migration service should exit successfully. No database schema or agent protocol changes are required for this patch.

Rebuild desktop apps and helpers or reinstall the CLI from v0.2.2. Check local permissions, then confirm versions in Settings → System overview. From the release checkout, verify all four downloads with `python3 scripts/release/sync.py --container "$(docker compose ps -q app)"`. To roll back, drain work and restore the v0.2.1 images, configuration and agents together.

## Upgrade to v0.2.3

From v0.2.2, drain active runs, stop agents and back up PostgreSQL and configuration. Use the same Compose project and volumes. Run `docker compose up --build -d --wait` and check that the migration exits successfully. No database or protocol changes are required.

Rebuild the native apps with their matching helpers or reinstall the CLI. Recheck macOS Accessibility and Screen Recording after replacing a local build. Verify the agent versions and availability in Settings → System overview, then run `python3 scripts/release/sync.py --container "$(docker compose ps -q app)"` from the release checkout to compare the bundled downloads. To roll back, drain work and restore the v0.2.2 images, configuration and agents together.

## Upgrade to v0.2.4

From v0.2.3, schedule downtime for the server and workers. Migrations 008–015 change how Relaydesk stores credentials, sessions and workflow history.

1. Pause triggers, drain jobs and resolve outstanding action approvals. Stop agents, host brokers and app replicas. Back up PostgreSQL, skill exports and protected configuration, including the original `runtime.env`. Keep the key separately from the database. Record mailbox identities and retain credentials for reconnection.
2. Keep the existing Compose project and volumes. Update custom paths from `src/` using the [repository map](../architecture/repository-map.md). Run `python3 scripts/init.py`, then `docker compose up --build -d --wait`. Check `docker compose ps -a` for a successful migration and a healthy app. If a stored connection cannot be decrypted, restore the matching `OPENAI_STORAGE_KEY` before retrying.
3. Reload the console. The initial workspace keeps its [OpenAI settings](#openai-settings). Configure a separate key and model for each other workspace. **Reconnect environment-only mailboxes** under **Triggers** in each workflow in the initial workspace. The server ignores old `MAIL_*` variables. Existing shared connections keep their cursors. New connections start a fresh baseline. Reconcile missed messages manually. Review [inbox recovery](../integrations/mail.md) before resuming triggers.
4. Verify [sign-in and recovery](../features/identity.md). Existing SSO configuration remains in effect from the environment. The default idle timeout is 30 minutes. Review [workflow limits](#workflow-run-limits) and [version history](../features/workflow-versions.md). Existing workflows start at v1. Earlier runs have no version number.
5. Rebuild or reinstall the agents and broker from the same revision. Check desktop modes and local app permissions before starting. Confirm versions in **Settings → System overview** and compare the four bundled downloads with `python3 scripts/release/sync.py --container "$(docker compose ps -q app)"`. Review the queue before resuming work.

**Rollback to v0.2.3** requires the pre-upgrade backup. Stop traffic and workers, preserve newer audit records and exports, then restore the matching database, configuration, exports, images and agents in isolation. Invalidate sessions and reconcile disabled accounts, rotated credentials, missed triggers and work completed since the backup. The old server ignores local MFA and directory blocks and uses shared OpenAI settings. Verify equivalent access controls before reopening the service.

## Upgrade to v0.2.5

From v0.2.4, plan downtime for the console, API and workers. For earlier installations, also follow the [v0.2.4 migration notes](#upgrade-to-v024).

1. Pause triggers and new submissions. Resolve outstanding approvals, drain the queue and stop desktop agents, brokers and app replicas. [Back up PostgreSQL](#backup-restore-and-upgrades), skill exports and protected configuration. Keep the original `.relaydesk/runtime.env` with its storage key separate from the database. Retain the previous images and agent packages.
2. Keep the Compose project, overrides and volumes. From v0.2.5 run `python3 scripts/init.py`, then `docker compose up --build -d --wait`. Check `docker compose ps -a` for exit code 0 on `migrate` and healthy `app` and `db` services. Verify `curl -fsS http://127.0.0.1:8787/api/health` on your configured port. Reload the console.
3. Migration 016 preserves enrolled authenticators and adds the [organization 2FA policy](../features/identity.md#organization-wide-two-factor-authentication) and a session flag. Verify that enrolled administrators can sign in. Migration 017 records each agent’s ability to pause and reserves the desktop during review. Both migrations can run again on restart.
4. Install the matching agents and helpers. Check local app permissions and **Settings → System overview**. Older compatible workers can still take ordinary jobs unless exact version matching is required. Only workers that advertise pause support can take jobs with required approval. Compare the four source downloads with `python3 scripts/release/sync.py --container "$(docker compose ps -q app)"`.
5. **Convert existing approval rules before resuming triggers.** Historical simulations and separate actions stay in the run history. New runs using those rules are blocked. Under **Required approval → Set up continuation**, review the live steps, keep preparation read-only and save a new workflow version. Check reviewer assignments, including group membership. Assigned requesters can now approve their own actions. Keep the window focused during review. Check the [approval recovery steps](../features/approvals.md#review-and-recover) and queue before reconnecting workers.

**Rollback to v0.2.4** requires a consistent pre-upgrade backup. Stop submissions, resolve or cancel paused runs and drain work. If 2FA was paused, [resume it and verify administrator access](../features/identity.md#upgrade-and-rollback). Stop workers and the app. Preserve newer audit evidence and reconcile changes in the target systems. Restore the matching database, configuration, exports, images and agents in isolation. Invalidate restored sessions and review account, factor, credential and trigger changes since the backup. Never start the older server with an outstanding continuation.

## Upgrade to v0.2.6

From v0.2.5, the [approval preview](../features/approvals.md#review-and-recover) changes only the console. There is no new database migration or agent protocol change. For older installations, follow the [v0.2.5 upgrade steps](#upgrade-to-v025) first, including the conversion of existing approval rules.

1. Pause triggers and submissions. Resolve pending approvals before restarting the app. A restart can discard the last screenshot. Drain the queue, stop workers and [back up](#backup-restore-and-upgrades) PostgreSQL, skill exports and protected configuration. Retain the previous images and agent packages.
2. Keep the Compose project, overrides, configuration and volumes. From v0.2.6 run `python3 scripts/init.py`, then `docker compose up --build -d --wait`. Check `docker compose ps -a` for exit code 0 on `migrate` and healthy `app` and `db` services. Verify `curl -fsS http://127.0.0.1:8787/api/health` on your configured port and reload the console.
3. Agents running v0.2.5 remain compatible unless exact version matching is enabled. In that case, install the matching v0.2.6 agents. Reconnect workers and check **Settings → System overview** before resuming triggers and submissions.

**Rollback to v0.2.5** follows the same pause, drain and backup steps. Redeploy the previous app and matching agents with the same configuration and volumes. No database downgrade is needed for this patch. Repeat the health checks and reload the console before resuming work.

## Workflow run limits

In **Workflow settings**, set the timeout, maximum model decisions per run (1–200, default 30) and consecutive repeated cycles (0–200, default 3). Consecutive screenshot requests count toward the step limit. The agent applies the same loop detection to screenshots as to other actions, comparing both the action sequence and the screen contents. Zero disables loop detection. Higher limits can increase provider costs. A low threshold may interrupt intentional repeats. Animated screens may evade exact matching.

Drain active jobs before upgrading. Run the normal migration job, then update the server, console and all workers. Migration 008 adds two constrained columns with defaults to existing workflows and can be reapplied. Older workers still stop at 30 decisions and ignore loop detection. New workers with an older server use 30 decisions and no detector. The limit columns alone are additive. For a full downgrade, follow the [v0.2.4 rollback procedure](#upgrade-to-v024).
