# Relaydesk 0.2.3

[![Checks](https://github.com/JohannesBauer98/Relaydesk/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/JohannesBauer98/Relaydesk/actions/workflows/checks.yml)
[![License Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)
[![Latest tag](https://img.shields.io/github/v/tag/JohannesBauer98/Relaydesk?label=latest%20tag)](https://github.com/JohannesBauer98/Relaydesk/tags)

[Latest release](https://github.com/JohannesBauer98/Relaydesk/releases/latest) · [Website](https://www.relaydesk.johannes-bauer.dev/en/) · [Deutsch](https://www.relaydesk.johannes-bauer.dev/) · [Downloads](https://www.relaydesk.johannes-bauer.dev/en/#downloads) · [Documentation](docs/README.md) · [One-minute demo](docs/features/demo.md) · [Changelog](CHANGELOG.md) · [Report a security issue](SECURITY.md)

**Self-hosted automation for desktop applications.** Define a task once, choose the computers allowed to run it and start it from the console, a signed webhook, an email or a schedule. Operators can follow each run and review the returned result without installing software on their own workstations.

[What’s new](#whats-new-in-023) · [Features](#features) · [Architecture](#architecture) · [Install](#install-the-server) · [First workflow](#create-your-first-workflow) · [Desktop modes](#choose-a-desktop-mode) · [Power management](#optional-power-management) · [Triggers](#configure-triggers) · [Enterprise deployment](#enterprise-deployment) · [Operations](#operations) · [Logs and troubleshooting](docs/operations/diagnostics.md)

![Workflow editor with three Computer Use actions and a settings panel](docs/assets/images/workflow-editor-after.png)

*The editor shows a sample workflow for checking the time in Berlin.*

> **Pilot scope**
>
> One installation serves one organization. [Workspaces](docs/features/workspaces.md) isolate teams. Only members with content access can read run inputs and results. The default Docker deployment uses one server and one PostgreSQL database. Use a dedicated test environment and non-sensitive data for the first evaluation. [Read the validation report](docs/development/validation.md) before approving a rollout.

## What's new in 0.2.3

Desktop agents wait for a stable new window after a new-window shortcut. A timeout now explains what prevented verification. Existing windows stay protected. On macOS, the driver checks which window has keyboard focus when several surfaces overlap. See [upgrade and rollback](docs/operations/operations.md#upgrade-to-v023).

## What's new in 0.2.2

This release updates FastAPI, Uvicorn, HTTPX and Psycopg. Denied requests retain the full route template in the audit log, including workspace prefixes. The agent protocol and database schema are unchanged from 0.2.1. See [upgrade and rollback](docs/operations/operations.md#upgrade-to-v022).

## What's new in 0.2.1

**Settings → System overview** shows server and desktop agent versions, compatibility and update guidance. Administrators can open **Downloads** there without registering a new computer. **Verify and save** checks compatibility before changing a profile. Workflow pools distinguish connected computers from those ready to take the job. Busy computers, blocked desktops and incompatible app restrictions do not count as ready. Jobs can still queue. The connection guide covers desktop apps and CLI setup. Review [upgrade and rollback](docs/operations/operations.md#upgrade-to-v021) before deploying, especially if you offer prebuilt downloads.

## What's new in 0.2.0

- **Desktop agents** — Run the [CLI](apps/agent/README.md) or try the [native test builds](apps/agent/native/README.md) for macOS, Windows and Linux X11. Both interfaces support [managed and local desktop modes](#choose-a-desktop-mode).
- **OpenAI settings and costs** — Workspace admins can [change the model or replace the key](docs/operations/operations.md#openai-settings) in the console. Run details show [estimated API cost](docs/integrations/openai.md#estimated-api-cost) when usage and prices are available.
- **Workflow editor** — Write and reorder Computer Use steps directly in a workflow. Keep its triggers and choose from [multiple inboxes](docs/integrations/mail.md#multiple-inboxes).
- **Desktop permissions** — [Choose apps or full desktop access](#local-desktop-access) in Relaydesk Agent. Review access per computer in the console.
- **Computers** — Edit or retire registrations and optionally [wake or resume workers](#optional-power-management) when jobs queue.
- **Run history** — Follow individual actions and OpenAI requests in the timeline. Admins can filter and export [audit events](docs/operations/operations.md#audit-history).

**Upgrading from v0.1.0?** Browser workers and the built-in Google search skill are retired. Migration pauses affected search workflows and cancels their queued jobs. Review existing Computer Use assignments before connecting a desktop worker. [Back up and follow the upgrade steps](docs/operations/operations.md#upgrade-from-v010-to-v020) before starting the new server.

## Features

| Area | What you can do |
| --- | --- |
| Workflows | Write instructions and select a pool of eligible computers. Set a 30–1,800 second execution timeout, require result review, pause or resume the workflow. |
| Manual runs | Enter a task parameter, start a run, watch its status and request cancellation. |
| Signed webhooks | Trigger a workflow from another service. Verify the signature and timestamp, deduplicate events by ID, and rotate or disable the signing secret. |
| Schedules | Choose an hourly, daily, weekday or weekly preset, or enter a five-field cron expression and time zone. Inspect the next occurrence. |
| Email | Select a Microsoft 365 or IMAP inbox per workflow. Match a sender and optional subject text, then pass a fixed value or the subject to the workflow. |
| [Power management](#optional-power-management) | Pair an outbound host agent, link approved targets to workers and start or resume machines when jobs queue. Optional idle actions apply only to dedicated machines started by Relaydesk. |
| Computers | Register physical machines or VMs. Check the last reported desktop mode, availability, last contact and occupancy. Disable a device or rotate its token. |
| OpenAI computer use | Use instructions and screenshots to control the desktop directly or work within approved apps. Supported actions include clicking, typing, scrolling, navigation keys and waiting. |
| Queue and recovery | Store jobs in PostgreSQL, assign one running job per worker, renew leases and identify interrupted runs that need investigation. |
| [Required approval](docs/features/approvals.md) | Gate a separate action after preparation. Choose reviewers, escalation and deadlines in the workflow. Desktop approval controls task dispatch only. |
| Results and approvals | Inspect the input, trigger, actor, computer, timing, result and errors. Search, filter and sort the full run history across pages. Workspace reviewers can approve or reject submitted results. |
| Identity and access | Manage local accounts, change passwords, connect Microsoft Entra ID or another OpenID Connect issuer, assign roles and disable access. |
| Audit and administration | Review sign-ins, configuration changes, run events and decisions. Open a run timeline or filter **Audit log** by **OpenAI requests**. Expand a request for its redacted JSON preview and match the response by request ID. See [audit operations](docs/operations/operations.md#audit-history). Check integration status in Settings. |

## Architecture

Docker runs the **control plane**. Each execution machine runs a separate **agent**, also called a worker. The agent initiates outbound requests, so it needs no inbound listening port. A computer can be offline when an event arrives. The server must remain available to receive events and dispatch schedules.

```mermaid
flowchart LR
    Mail["Graph or IMAP"] <-->|Inbox polling| Clock["Scheduler and inbox reader"]
    Clock --> DB[("PostgreSQL")]
    UI["Web console"] -->|Manual run| API["Relaydesk API"]
    Hook["External system"] -->|Signed webhook| API
    IDP["Entra ID or OIDC"] <-->|Sign-in| API
    API <-->|Computer Use| Model["OpenAI"]
    API <--> DB
    Worker["Computer or VM agent"] -->|Poll and report| API
    Worker --> Desktop["Desktop window"]
    Host["Optional host agent"] -->|Poll and report| API
    Host -->|Start or resume| Target["Approved machine or VM"]
```

**What leaves your network?** For computer use, the worker sends the target screenshot to Relaydesk. The server sends it to OpenAI with the instructions, input and recent action context. The OpenAI key stays on the server. The target application receives the actions performed there. Inputs and results persist in PostgreSQL. Read [model limits and data handling](docs/integrations/openai.md) and [mailbox permissions](docs/integrations/mail.md).

### How a computer-use run works

```mermaid
sequenceDiagram
    participant R as Relaydesk
    participant A as Agent
    participant T as Target app
    participant M as OpenAI
    A->>R: Poll for work
    R-->>A: Job, input and temporary lease
    loop Until a result, stop or timeout
        A->>T: Capture the configured window or desktop
        A->>R: Send screenshot and feedback
        R->>M: Request the next decision
        M-->>R: Proposed actions or final answer
        R-->>A: Return validated decision
        opt Action requested and locally permitted
            A->>T: Perform the action
        end
    end
    A->>R: Report result or error
    R->>R: Record outcome and optional review
```

**When does approval happen?** [Required approval](docs/features/approvals.md) pauses the run after preparation, before a separate desktop task or simulation. **Completion review** records acceptance or rejection of the final result after execution. Neither can undo clicks. Use a read-only account for preparation and enforce consequential decisions in the target application.

## Install the server

### Choose a deployment

| | Local evaluation | Shared enterprise pilot |
| --- | --- | --- |
| Server | Docker and a desktop worker on the same Mac | Always-on Docker host on a private network |
| Console | [http://127.0.0.1:8787](http://127.0.0.1:8787) | HTTPS reverse proxy at a dedicated hostname |
| Workers | One dedicated desktop session | Dedicated low-privilege accounts on assigned computers or VMs |
| Credentials | Local admin, one agent token | Individual accounts, separate agent tokens, optional SSO and mailbox credentials |

On the server, use a macOS or Linux shell, Python 3.9 or later (3.12 recommended) and Docker with a Compose plugin that supports `docker compose up --wait`. The build downloads base images and Python dependencies. Node.js is only needed for development checks. **A model key is optional for installation and required for runs.**

### Start from source

If you received a source ZIP, extract it and open the directory containing `compose.yaml`. Keep hidden files such as `.env.example`. With repository access, you can instead clone the source.

```sh
git clone https://github.com/JohannesBauer98/Relaydesk.git
cd Relaydesk
```

For [v0.2.3](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.3), extract the server source ZIP or run `git switch --detach v0.2.3` in the fresh clone. Use a separate Compose project and an unused local port when testing alongside another installation.

Run the following from the project root. The initializer generates installation-specific credentials under `.relaydesk/`. It preserves existing configuration.

```sh
docker compose version
python3 scripts/init.py
test -e .env || (umask 077 && cp .env.example .env)
docker compose up --build -d --wait
docker compose ps -a
curl -fsS http://127.0.0.1:8787/api/health
```

**Expected result** — `db` and `app` are healthy, `migrate` has exited with code 0, and the health endpoint returns `{"ok":true}`. If you change `RELAYDESK_PORT`, update the URLs and worker configuration accordingly.

1. Open [the console](http://127.0.0.1:8787) on the Docker host. For remote administration, set up [HTTPS](docs/operations/operations.md#https-and-credentials) before continuing.
2. Sign in as `admin`. Retrieve only `BOOTSTRAP_PASSWORD` from `.relaydesk/app.env` using a trusted local editor. On macOS you can copy just the value with the command below.
3. Choose **Settings → Change password**. Store the new password securely. The bootstrap password is used only when the first account is created.

```sh
awk -F= '/^BOOTSTRAP_PASSWORD=/{printf "%s",$2}' .relaydesk/app.env | pbcopy
```

Keep `.env`, `.relaydesk/`, database backups and resolved Compose configuration private. Distribute only clean source archives. Never copy a configured server checkout to another customer or worker.

### Download the agent

In **Computers → Add computer**, choose Windows, macOS, Linux (X11) or CLI. **This device** identifies the browser's desktop OS when available. Choose the actual target OS separately when registering another computer. CLI works across platforms. Downloading does not register a computer or include a token.

The Docker build creates **Source · ZIP** downloads from the same checkout. Extract the whole archive and follow its README. Desktop source packages require a local build using the [native build instructions](apps/agent/native/README.md). The [CLI](apps/agent/README.md) runs from the extracted directory with Python.

### Automatic Apple Silicon downloads on the release Mac

After the first successful [local macOS release](apps/agent/native/README.md#local-developer-id-releases),
enable the optional Compose file on the same Mac. Add
`COMPOSE_FILE=compose.yaml:compose.macos.yaml` to the local `.env` (preserve any
existing overrides). With the server already on the matching schema, drain
active work and run `docker compose up -d --build --no-deps --wait app` once.
This recreates the app and mounts only `dist/releases` read-only. Keep write
access to this directory restricted to trusted release operators. Keep the
directory itself in place while the service is running.

Each successful `apps/agent/native/macos/release.sh --release` makes
`dist/releases/<server-version>/arm64/macos.zip` available when the server
runs that version. Refresh the console and open **Settings → System overview
→ Downloads** as an administrator. The macOS desktop ZIP is for Apple Silicon
only. No restart is needed for new packages. The release script checks Apple
signatures and notarization before placing the ZIP. The server checks metadata
and any configured Ed25519 signature, so add `macos.zip.sig` beside the ZIP if
that policy is enabled. Never copy unverified builds into this directory.

The mount takes precedence over a flat macOS package. A missing or rejected
package leaves the source download available. Retain older version folders for
rollback. To disable the mount, remove the override from `.env` and recreate
the app. Other platforms continue to use flat packages.

### Operator-provided packages

To offer prebuilt ZIPs, mount a trusted directory read-only on the app service, for example `./packages:/app/packages:ro` under `services.app.volumes` in a Compose override. Supply any of `windows.zip`, `macos.zip`, `linux.zip` and `cli.zip`. Each prebuilt ZIP must contain a root `relaydesk.json` with the exact version and target, for example `{"version":"0.2.3","target":"windows"}`. The console falls back to source for missing or incompatible metadata. This check does not authenticate the publisher. Only distribute verified builds for your deployment's architectures and server revision. Include setup instructions and follow the platform signing requirements. Keep credentials and profiles out of the archives. Reopen the dialog after adding or removing files to refresh the labels. Removing a ZIP restores its source option.

## Create your first workflow

### Configure OpenAI and test the queue

Each workspace needs a distinct server-side OpenAI API key, even for a queue check. Saving the key contacts OpenAI. Verify project access and budget first. Keep all eligible workers stopped until you have cancelled the test run so no worker can send screenshots or execute actions.

1. As a workspace admin, select the workspace and open **Settings → OpenAI → Edit settings**. Enter a project API key, click **Load models**, choose a model with computer use support and save. With a saved key the list loads automatically. Relaydesk checks model access before saving. The first successful run verifies computer use.

   ![OpenAI workspace settings with a saved key and a reloadable model list](docs/assets/images/dynamic-models/after.jpg)

2. Under **Computers → Add computer**, register `Docs 01` with its actual operating system. Save the one-time token privately.
3. Under **Workflows → New workflow**, enter `Test routing` as the workflow name. Name the first step `Read a document title` and enter these instructions.

   > Select the approved document viewer. Read the title of the visible document. If no document is visible, stop. Do not type, open files or follow links.

4. Find the full installation path of the document viewer on the test computer. If using the CLI, [install the worker](apps/agent/README.md#install-from-the-repository-root) and [preview supported apps](apps/agent/README.md#managed-desktop-apps) with `--managed-apps --list-desktop-apps`. The preview runs locally without claiming work.
5. Open **Workflow settings** and select `Docs 01`. Desktop permissions appear once the agent reports them. Enable result review and choose **Create workflow**.
   Use **+** between nodes to add steps before saving. To start automatically, configure **Triggers**. Relaydesk saves the workflow first, then activates each selected trigger separately. If a trigger fails, open **Triggers** on the saved workflow to review and configure it again.

6. Choose **Run** and enter `queue test`. Verify that the run is queued and cancel it. Check **Audit log** and confirm the queue is empty before starting a worker.

### Connect a worker and run the task

Use a dedicated, unlocked desktop session. Open a non-sensitive sample document in the viewer. For this walkthrough, connect `Docs 01` in managed mode using **one** of these options.

- **CLI** — [Pair the worker](apps/agent/README.md#pair-an-agent) and start it with [`--managed-apps --allow-app "PATH"`](apps/agent/README.md#managed-desktop-apps).
- **Graphical agent** — Follow the [native setup](apps/agent/native/README.md#connect-a-computer). Open **App access**, select **Selected apps**, choose **Verify and save**, allow the viewer in **App access**, then **Start agent**.

In **Computers → Desktop agents**, wait for `Docs 01` to report **Selected apps**. [Verify the reported viewer](#local-desktop-access) and confirm the worker is available before submitting the task.

**This run sends screenshots to OpenAI and can incur charges.** Choose **Run**, enter `Read the title` and compare the result with your sample document before approving or rejecting it under **Approvals**.
Check the decision in **Audit log**. When finished, press Ctrl+C in the CLI or choose **Stop agent** in the app.

![Sample run awaiting review with the input, result, assigned computer, timestamps and approval controls](docs/assets/images/review.png)

*Sample scheduled run with estimated API cost and the timeline filtered to OpenAI requests. A manual run shows the initiating user instead.*

## Choose a desktop mode

Choose the mode on the computer that runs the agent. The console shows the last mode reported when the worker polled for work. **Verify and save** checks the registration without polling, so a new worker shows **Not reported** until it starts.

| Desktop mode | Standalone CLI flag | App access |
| --- | --- | --- |
| Selected apps | `--managed-apps` | The default for new agent profiles. Choose apps locally. Only allowed paths are reported to the console. Without an allowed app the worker waits. |
| Full desktop access | `--desktop` | The model controls the full desktop from the first screenshot, including the Dock or taskbar. For restricted jobs, use a managed worker or explicit local approvals. |

![Computers showing reported desktop modes, worker availability and a host with two linked computers](docs/assets/images/desktop-modes/overview-after.png)

Under **Host agents**, **Desktop mode** summarizes linked workers and **Power control** lists the providers reported by the host. Admins can choose **Edit** to inspect links or **Edit → More actions** to view details, rotate tokens, change access or delete a registration.

**Saving Full desktop access clears the local profile’s grants.** The console updates on the next poll. Let active work finish and stop the agent. In the native app, open **App access → Desktop mode**, choose **Verify and save**, then **Start agent**. The saved mode also applies at login. For [CLI profiles](apps/agent/README.md#use-the-app-profile-from-the-cli), use `profile verify` with the console URL and `--mode managed` or `--mode desktop`, then `profile start`. When switching back to managed mode, approve the apps again.

## Local desktop access

In **Relaydesk Agent → App access**, search for supported apps and allow only those needed. In **Computers → Desktop agents → Edit → App access**, administrators can review the latest report. The console cannot grant access or change the mode.

**Upgrade:** Stop workers and back up the database before upgrading both sides. Central grants expire. Reapprove apps locally before resuming work. For token-file or environment-based automation, add one `--allow-app` per path. See [managed CLI examples](apps/agent/README.md#managed-desktop-apps) and [migration and rollback](docs/contract.md#managed-workers).

In the workflow editor, select a computer pool and review **Desktop permissions**. Every new workflow uses the selected computer's local permissions when it claims a job. Adding an app makes it available to all such workflows, including queued jobs. Use separate computers for different access needs. Existing workflow limits remain in effect and cannot be edited in the console. See [isolation limits](apps/agent/README.md#workflow-app-permissions).

![Local app switches in Relaydesk Agent](docs/assets/images/local-access/macos-after.png)

[Full desktop access in the agent](docs/assets/images/local-access/macos-full.png) · [Read-only report in the console](docs/assets/images/local-access/workflow-full-after.png)

## Optional power management

Under **Computers → Add host**, choose a provider example and issue a host token. Follow the setup steps in the dialog to configure a separate always-on broker. Reopen the guide under **Host agents → Edit → More actions → Setup guide**. Under **Edit → Power management** on a registered worker, select a reported machine and choose how it should start. Keep idle actions disabled until you have tested a complete cycle in a dedicated environment. Starting a VM can cost money. A broker cannot wake itself.

![Power management dialog linking Reports VM to a Parallels Desktop host with automatic resume enabled](docs/assets/images/power-after.png)

The initial adapters cover Parallels Desktop, Hyper-V, Proxmox VE, vSphere, Azure, EC2, Tart, libvirt, Wake-on-LAN, Redfish and IPMI. Automated tests use simulated provider responses. Qualify each OS, CLI and management API before deployment. See [policy behavior and upgrade notes](docs/operations/operations.md#power-management).

## Configure triggers

Search by workflow, step name, trigger or mailbox and filter by active or paused status. Open a workflow and select a node on the left. Admins can edit its instructions on the right, insert actions with **+**, reorder by dragging or using the arrows, and undo the last deletion. At least one action must remain. **Edit as text** updates all actions together. Keep the separator lines between actions.

**Completion** sets the expected result and optional result review. **Workflow settings** shows the pool, app permissions, server model and timeout. Select **Save workflow** to apply changes. Trigger changes use their own confirmation dialogs. Computer Use receives the ordered preparation instructions and expected result as a single task. [Required approval](docs/features/approvals.md) optionally gates one additional task or simulation. Step names organize the editor. They do not execute actions or create separate checkpoints.

The trash button opens a confirmation dialog. Deletion disables the webhook and removes the schedule, email rule and computer assignments. Past runs and audit records remain available. Finish or cancel queued and running jobs before editing or deleting.

Workspace admins can open **Version history** to compare saved definitions and restore an earlier one as a new, paused version. See [Workflow versions and rollback](docs/features/workflow-versions.md) for what stays unchanged and how to resume safely.

Manual submission is available on every active workflow. Each successful trigger can start a new billable Computer Use run. Admins can add a webhook, one schedule and one email rule to the same workflow under **Workflows → workflow name → Triggers**. All four routes use the same steps, computer pool, timeout and review policy.

**To test delivery without executing actions**, stop the worker and enable `Test routing`. Configure a trigger and confirm that a queued run appears with the expected source and input. Remove the trigger and pause the workflow to cancel queued jobs before reconnecting the worker.

### Signed webhook

Choose **Enable webhook** and store the signing secret when shown. Copy the webhook URL from the workflow. Run the sender from the project root, replacing the example URL with your own. It prompts for the secret or reads `RELAYDESK_WEBHOOK_SECRET`.

```sh
python3 scripts/trigger.py http://127.0.0.1:8787/api/hooks/1 "Read the title" --key docs-example-001
```

HTTP 202 means the server accepted the event. The sender prints the event ID, run ID and current status. Search for the run ID in **Runs** to check the outcome. Retry the same event with the same ID and input. A different input with that ID returns 409. Use a new ID for a new event.

| Request part | Required value |
| --- | --- |
| Body | UTF-8 JSON such as `{"input":"Read the title"}` with `Content-Type: application/json` |
| `Idempotency-Key` | Stable event ID, 1–120 ASCII letters, digits or `._:-` |
| `X-Relaydesk-Timestamp` | Unix seconds within five minutes of server time |
| `X-Relaydesk-Signature` | Lowercase hex HMAC-SHA256 using the displayed UTF-8 secret and the exact bytes of `timestamp + "." + event_id + "." + raw_body` |

Refresh the timestamp on late retries. Rotate or disable the secret in the console. See the [reference sender](scripts/trigger.py) and [API contract](docs/contract.md).

### Recurring schedule

Choose **Add schedule**, set a preset or custom expression, select an IANA time zone, provide a fixed input and check the displayed next run. For a first test with the worker stopped, use `* * * * *` in `UTC`. Look for one queued run with source `schedule` after the next minute, then remove the schedule and pause the workflow.

| Five-field cron | Zone | Expected behavior |
| --- | --- | --- |
| `0 9 * * 1-5` | `Europe/Berlin` | Weekdays at 09:00 local time |
| `*/15 * * * *` | `UTC` | Every 15 minutes |
| `30 7 1 * *` | `Europe/London` | First day of each month at 07:30 local time |

The fields are minute, hour, day of month, month and day of week. The scheduler checks about every three seconds. For a fixed 02:30 Berlin schedule, a missing spring time moves to 03:00 and the repeated autumn time runs once. Use UTC for uniform intervals.

After server downtime, Relaydesk queues at most one overdue slot per workflow. If only the workers are offline, every occurrence can accumulate in the queue. Pausing a workflow cancels queued jobs, allows active runs to finish and skips events during the pause. Removing a trigger alone does not cancel queued work.

### Email

Follow the [Microsoft Graph or IMAP setup guide](docs/integrations/mail.md). As an organization admin, open **Default → Settings → Mailbox connections → Connect mailbox**. Connect one or more dedicated inboxes and wait for **Last checked**. Choose **Add email rule**, select an inbox, enter an exact sender and an optional subject substring, then select a fixed input or the normalized subject.

For a first test, configure an authorized test sender, the subject filter `[Docs]` and fixed input `Read the title`. After saving the rule, deliver a matching test message and verify the input of the resulting run under **Runs**. A message without `[Docs]` should produce no run.

The server checks for new mail about once per minute. Rules ignore historical messages. Sender and subject matching ignores case. Bodies and attachments are excluded. Sender addresses can be spoofed. Restrict delivery at the mail gateway and treat subject text as untrusted input.

## Enterprise deployment

See [deployment controls and recovery](docs/operations/controls.md) for optional access policies, capacity limits, signed packages, monitoring, retention and backup jobs.

### Access and identity

| Role | Permissions |
| --- | --- |
| Viewer | Read workspace metadata and status |
| Operator | Read inputs and results, start and cancel runs |
| Reviewer | Read run content and review results |
| Auditor | Search and export event metadata |
| Workspace admin | Manage OpenAI settings, members, resources, triggers, reviews and workspace audit |
| Organization admin | Manage accounts and create workspaces. Workspace access requires membership. |

See [Identity operations](docs/features/identity.md) for local MFA, password recovery, session revocation, directory events, emergency monitoring and access reviews. Sessions now expire after 30 minutes of inactivity by default.

Create individual accounts under **Users**. Role changes and disabling a user invalidate that user's sessions. Keep a separate local administrator account for recovery. To use **Microsoft Entra ID** or another OIDC issuer, register the web callback `/api/sso/callback` and open **Settings → Configure SSO → Local accounts and SSO** as an organization administrator. Local login remains available by default. Follow the [SSO guide](docs/integrations/sso.md). The default required app role is `Relaydesk.User`. New SSO identities require a direct grant or mapped group. See [workspace setup, migration and rollback](docs/features/workspaces.md). Mail access uses separate credentials.

### Before connecting business applications

- [ ] Use a dedicated hostname, trusted HTTPS certificate and private network access. Set `COOKIE_SECURE=true`. Keep PostgreSQL private. See the [reverse proxy example](docs/operations/operations.md#https-and-credentials).
- [ ] Use separate deployments for different organizations and dedicated workspaces and computers for teams. Each deployment supports one trusted issuer and [multiple monitored inboxes](docs/integrations/mail.md#multiple-inboxes). Each workflow can monitor one inbox.
- [ ] Give each execution session a distinct token, a low-privilege account and restricted network access. Never share an interactive desktop during automation.
- [ ] Agree which data may appear in screenshots, go to OpenAI, and persist in results, logs and backups. Set retention and spending limits.
- [ ] Test user revocation, expired leases, duplicate webhook delivery, recovery after a partial write and the actual business success criteria.
- [ ] Test backup restoration and representative load. Power management requires a separate host agent. The default deployment does not provide automatic failover, VM provisioning, login or MFA handling.

## Operations

Set positive integers in `.env` and recreate the app to change capacity.
`RELAYDESK_DB_POOL_SIZE` caps PostgreSQL connections per app process (default 16).
Budget for all replicas, migrations and administrative access before increasing it.
`RELAYDESK_INFERENCE_LIMIT` reserves one model slot per running job (default 8).
Use the same limit on all app replicas sharing a database. Extra jobs stay queued
until a worker polls after a slot opens. Waiting in the queue does not consume
the workflow timeout. A run keeps its slot between model calls, including while
the desktop performs actions. Size for provider limits and screenshot memory.
Drain running jobs before lowering the limit to avoid delays on existing leases.

| Task | Procedure |
| --- | --- |
| Check services | `docker compose ps -a` and `curl -fsS http://127.0.0.1:8787/api/health` on the server |
| Stop and restart | `docker compose down`, then `docker compose up -d --wait`. Named volumes persist. **Do not use `down -v` on a deployment you intend to keep.** |
| Upgrade | Follow the [v0.1.0 to v0.2.0 upgrade and rollback guide](docs/operations/operations.md#upgrade-from-v010-to-v020) before starting the new revision. |
| Scale execution | Add equivalent workers when creating or editing a workflow. Each worker handles one active job. Monitor queue age, model quotas and application licensing. |
| Edit instructions | Open the workflow and select an action. Saving a legacy workflow creates its own copy of the instructions. See [SKILL.md storage](docs/operations/operations.md#skill-files). |
| Change a pool or step | Pausing cancels queued runs. Let active runs finish, then choose **Workflows → Edit**. Review the retained triggers and app permissions before resuming. |
| Investigate an interruption | Inspect the target before retrying. Cancellation is cooperative. A lost lease marks the outcome uncertain and does not automatically reissue the job. |
| Troubleshoot a failed login or startup | Follow [Find and share logs](docs/operations/diagnostics.md). With Docker access, run `docker compose logs --since 30m app migrate` without signing in. Share only a reviewed excerpt from the relevant structured log. |
| Trace who did what | Search **Audit log** by request ID or run ID in the relevant workspace. Auditors can export event metadata. Administrators can also see details. Each export page holds up to 200 events. |

Technical logs rotate independently of [PostgreSQL audit history](docs/operations/operations.md#audit-history). Disabling the Python log writer leaves auditing enabled. Back up PostgreSQL separately and restrict access to audit exports. A database outage can leave gaps in the audit history.

For diagnostics, backup commands and recovery steps see [Operations](docs/operations/operations.md). For acceptance evidence and remaining platform checks see [Validation](docs/development/validation.md). Developers can run `make check` and `make integration` as described in the [contributor guide](AGENTS.md). Both checks run without live OpenAI credentials.

## License

Relaydesk is licensed under [Apache-2.0](LICENSE). Bundled Lucide icons have a [separate license](apps/console/vendor/LUCIDE-LICENSE.txt). Model services and target applications are supplied separately.
