# Relaydesk 0.2.0

**Self-hosted automation for desktop applications.** Define a task once, choose the computers allowed to run it and start it from the console, a signed webhook, an email or a schedule. Operators can follow each run and review the returned result without installing software on their own workstations.

[What’s new](#whats-new-in-020) · [Features](#features) · [Architecture](#architecture) · [Install](#install-the-server) · [First workflow](#create-your-first-workflow) · [Desktop modes](#choose-a-desktop-mode) · [Power management](#optional-power-management) · [Triggers](#configure-triggers) · [Enterprise deployment](#enterprise-deployment) · [Operations](#operations)

![Relaydesk workflow editor showing four triggers, two computers with restricted apps, a document title skill and a review policy](docs/images/workflow.png)

*The English console with sample data. The example uses two eligible workers. Only one claims each run.*

> **Pilot scope**
>
> One installation serves one organization. All signed-in users can read workflow inputs and results. The default Docker deployment uses one server and one PostgreSQL database. Use a dedicated test environment and non-sensitive data for the first evaluation. [Read the validation report](docs/validation.md) before approving a rollout.

## What's new in 0.2.0

- **Desktop agents** — Run the [CLI](src/agent/README.md) or try the [native test builds](src/native/README.md) for macOS, Windows and Linux X11. Both interfaces support [managed and local desktop modes](#choose-a-desktop-mode).
- **OpenAI settings and costs** — Admins can [change the model or replace the key](docs/operations.md#openai-settings) in the console. Run details show [estimated API cost](docs/openai.md#estimated-api-cost) when usage and prices are available.
- **Workflows and skills** — Edit a workflow without losing its triggers, choose from [multiple inboxes](docs/mail.md#multiple-inboxes) and manage reusable [skill files](docs/operations.md#skill-files).
- **Desktop permissions** — [Limit each workflow](#limit-desktop-apps-per-workflow) to specific locally approved apps on each operating system.
- **Computers** — Edit or retire registrations and optionally [wake or resume workers](#optional-power-management) when jobs queue.
- **Run history** — Follow individual actions and OpenAI requests in the timeline. Admins can filter and export [audit events](docs/operations.md#audit-history).

**Upgrading from v0.1.0?** Browser workers and the built-in Google search skill are retired. Migration pauses affected search workflows and cancels their queued jobs. Review existing Computer Use assignments before connecting a desktop worker. [Back up and follow the upgrade steps](docs/operations.md#upgrade-from-v010-to-v020) before starting the new server.

## Features

| Area | What you can do |
| --- | --- |
| Workflows | Bind one reusable skill to a pool of eligible computers. Set a 30–1,800 second execution timeout, require result review, pause or resume the workflow. |
| Manual runs | Enter a task parameter, start a run, watch its status and request cancellation. |
| Signed webhooks | Trigger a workflow from another service. Verify the signature and timestamp, deduplicate events by ID, and rotate or disable the signing secret. |
| Schedules | Choose an hourly, daily, weekday or weekly preset, or enter a five-field cron expression and time zone. Inspect the next occurrence. |
| Email | Select a Microsoft 365 or IMAP inbox per workflow. Match a sender and optional subject text, then pass a fixed value or the subject to the skill. |
| [Power management](docs/providers.md) | Pair an outbound host agent, link approved targets to workers and start or resume machines when jobs queue. Optional idle actions apply only to dedicated machines started by Relaydesk. |
| Computers | Register physical machines or VMs. Check the last reported desktop mode, availability, last contact and occupancy. Disable a device or rotate its token. |
| OpenAI computer use | Use instructions and screenshots to control the desktop directly or work within approved apps. Supported actions include clicking, typing, scrolling, navigation keys and waiting. |
| Queue and recovery | Store jobs in PostgreSQL, assign one running job per worker, renew leases and identify interrupted runs that need investigation. |
| Results and approvals | Inspect the input, trigger, actor, computer, timing, result and errors. Search, filter and sort the full run history across pages. Admins can approve or reject submitted results. |
| Identity and access | Manage local accounts, change passwords, connect Microsoft Entra ID or another OpenID Connect issuer, assign roles and disable access. |
| Audit and administration | Review sign-ins, configuration changes, run events and decisions. Open a run timeline or filter **Audit log** by **OpenAI requests**. Expand a request for its redacted JSON preview and match the response by request ID. See [audit operations](docs/operations.md#audit-history). Check integration status in Settings. |

## Architecture

Docker runs the **control plane**. Each execution machine runs a separate **agent**, also called a worker. The agent initiates outbound requests, so it needs no inbound listening port. A computer can be offline when an event arrives. The server must remain available to receive events and dispatch schedules.

```mermaid
flowchart LR
    Mail["Graph or IMAP"] <-->|Inbox polling| Clock["Scheduler and inbox reader"]
    Clock --> DB[("PostgreSQL")]
    UI["Web console"] -->|Manual run| API["Relaydesk API"]
    Hook["External system"] -->|Signed webhook| API
    IDP["Entra ID or OIDC"] <-->|Sign-in| API
    API <-->|Computer skills| Model["OpenAI"]
    API <--> DB
    Worker["Computer or VM agent"] -->|Poll and report| API
    Worker --> Desktop["Desktop window"]
    Host["Optional host agent"] -->|Poll and report| API
    Host -->|Start or resume| Target["Approved machine or VM"]
```

**What leaves your network?** For computer use, the worker sends the target screenshot to Relaydesk. The server sends it to OpenAI with the instructions, input and recent action context. The OpenAI key stays on the server. The target application receives the actions performed there. Inputs and results persist in PostgreSQL. Read [model limits and data handling](docs/openai.md) and [mailbox permissions](docs/mail.md).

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

**Approval happens after execution.** It records acceptance of a result. It cannot prevent or reverse an action. Keep consequential decisions under separate controls in the target application.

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

To install the release once the `v0.2.0` tag is published, run `git switch --detach v0.2.0` in the fresh clone. Otherwise the clone follows the default branch.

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

1. Open [the console](http://127.0.0.1:8787) on the Docker host. For remote administration, set up [HTTPS](docs/operations.md#https-and-credentials) before continuing.
2. Sign in as `admin`. Retrieve only `BOOTSTRAP_PASSWORD` from `.relaydesk/app.env` using a trusted local editor. On macOS you can copy just the value with the command below.
3. Choose **Settings → Change password**. Store the new password securely. The bootstrap password is used only when the first account is created.

```sh
awk -F= '/^BOOTSTRAP_PASSWORD=/{printf "%s",$2}' .relaydesk/app.env | pbcopy
```

Keep `.env`, `.relaydesk/`, database backups and resolved Compose configuration private. Distribute only clean source archives. Never copy a configured server checkout to another customer or worker.

## Create your first workflow

### Configure OpenAI and test the queue

Computer Use requires a server-side API key, even for a queue check. Saving the key contacts OpenAI. Verify project access and budget first. Keep all eligible workers stopped until you have cancelled the test run so no worker can send screenshots or execute actions.

1. As an admin, open **Settings → OpenAI → Edit settings**. Choose a model (default `gpt-6.2-sol`), enter a project API key and save. Relaydesk checks model access before saving. The first successful run verifies computer use.

   ![Initial OpenAI settings with the default model and an empty API key field](docs/images/openai-dialog.png)

2. Under **Computers → Add computer**, register `Docs 01` with its actual operating system. Save the one-time token privately.
3. Under **Skills → Create skill**, name the skill `Read a document title` and enter these instructions.

   > Select the approved document viewer. Read the title of the visible document. If no document is visible, stop. Do not type, open files or follow links.

4. Find the full installation path of the document viewer on the test computer. If using the CLI, [install the worker](src/agent/README.md#install-from-the-repository-root) and [preview supported apps](src/agent/README.md#managed-desktop-apps) with `--managed-apps --list-desktop-apps`. The preview runs locally without claiming work.
5. Create a workflow named `Test routing`. Select the skill and `Docs 01`. Under **Workflow apps**, select the viewer. If the computer has yet to connect, enter the installation path with **Add app**. Enable result review.
6. Choose **Run** and enter `queue test`. Verify that the run is queued and cancel it. Check **Audit log** and confirm the queue is empty before starting a worker.

### Connect a worker and run the task

Use a dedicated, unlocked desktop session. Open a non-sensitive sample document in the viewer. For this walkthrough, connect `Docs 01` in managed mode using **one** of these options.

- **CLI** — [Pair the worker](src/agent/README.md#pair-an-agent) and start it with [`--managed-apps --allow-app "PATH"`](src/agent/README.md#managed-desktop-apps).
- **Graphical agent** — Follow the [native setup](src/native/README.md#connect-a-computer). Select **Managed desktop apps**, choose **Verify and save**, allow the viewer in **App access**, then **Start agent**.

In **Computers → Workers**, wait for `Docs 01` to report **Managed desktop apps**. [Verify the reported viewer](#limit-desktop-apps-per-workflow) and confirm the worker is available before submitting the task.

**This run sends screenshots to OpenAI and can incur charges.** Choose **Run**, enter `Read the title` and compare the result with your sample document before approving or rejecting it under **Approvals**.
Check the decision in **Audit log**. When finished, press Ctrl+C in the CLI or choose **Stop agent** in the app.

![Sample run awaiting review with the input, result, assigned computer, timestamps and approval controls](docs/images/review.png)

*Sample scheduled run with estimated API cost and the timeline filtered to OpenAI requests. A manual run shows the initiating user instead.*

## Choose a desktop mode

Choose the mode on the computer that runs the agent. The console shows the last mode reported when the worker polled for work. **Verify and save** checks the registration without polling, so a new worker shows **Not reported** until it starts.

| Desktop mode | Standalone CLI flag | App access |
| --- | --- | --- |
| Managed desktop apps | `--managed-apps` | The default for new agent profiles. Choose apps locally. Only allowed paths are reported to the console. The worker skips workflows set to **Use worker settings**. |
| Desktop apps | `--desktop` | The model controls the full desktop from the first screenshot, including the Dock or taskbar. Use **Use worker settings**. For restricted jobs, use a managed worker or explicit local approvals. |

![Computers showing reported desktop modes, worker availability and a host with two linked computers](docs/images/desktop-modes/overview-after.png)

Under **Host agents**, **Desktop mode** summarizes linked workers and **Power control** lists the providers reported by the host. Admins can choose **Edit** to inspect links or **Edit → More actions** to view details, rotate tokens, change access or delete a registration.

**Saving Desktop apps clears the local profile’s grants.** The console updates on the next poll. Let active work finish and stop the agent. In the native app, select **Desktop mode**, choose **Verify and save**, then **Start agent**. The saved mode also applies at login. For [CLI profiles](src/agent/README.md#use-the-app-profile-from-the-cli), use `profile verify` with the console URL and `--mode managed` or `--mode desktop`, then `profile start`. When switching back to managed mode, approve the apps again.

## Limit desktop apps per workflow

In **Relaydesk Agent → App access**, search for supported apps and allow only those needed. In **Computers → Workers → Edit → App access**, administrators can review the latest report. The console cannot grant access or change the mode.

**Upgrade:** Stop workers and back up the database before upgrading both sides. Central grants expire. Reapprove apps locally before resuming work. For token-file or environment-based automation, add one `--allow-app` per path. See [managed CLI examples](src/agent/README.md#managed-desktop-apps) and [migration and rollback](docs/contract.md#managed-workers).

Under **Workflow apps**, select one to six locally allowed apps per platform. A single computer must allow the full selection for its platform. The list updates when the agent reports changes. Verify the saved permissions under **Computer pool**. See the [worker setup and isolation limits](src/agent/README.md#workflow-app-permissions) before deployment.

![Computer pool showing the allowed PDF viewer for Linux, macOS and Windows](docs/images/app-access-details.png)

*Sample PDF workflow. [Select managed apps](docs/images/local-access/workflow-selection-after.png) or [add](docs/images/app-access-add.png), [edit](docs/images/app-access-edit.png) and [remove](docs/images/app-access-remove.png) individual paths.*

## Optional power management

Under **Computers → Add host**, choose a provider example and issue a host token. Follow the [provider guide](docs/providers.md) to configure a separate always-on broker. Under **Edit → Power management** on a registered worker, select a reported machine and choose how it should start. Keep idle actions disabled until you have tested a complete cycle in a dedicated environment. Starting a VM can cost money. A broker cannot wake itself.

![Power management dialog linking Reports VM to a Parallels Desktop host with automatic resume enabled](docs/images/power-after.png)

The initial adapters cover Parallels Desktop, Hyper-V, Proxmox VE, vSphere, Azure, EC2, Tart, libvirt, Wake-on-LAN, Redfish and IPMI. Automated tests use simulated provider responses. Qualify each OS, CLI and management API before deployment. See [policy behavior and upgrade notes](docs/operations.md#power-management).

## Configure triggers

Search by workflow, skill, trigger or mailbox and filter by active or paused status. Select a workflow name to manage triggers. Admins can choose **Edit** to change the name, skill, pool, timeout or review policy while keeping all triggers. The trash button opens a confirmation dialog. Deletion disables the webhook and removes the schedule, email rule and computer assignments. Past runs and audit records remain available. Finish or cancel queued and running jobs before editing or deleting.

Manual submission is available on every active workflow. Each successful trigger can start a new billable run for an OpenAI skill. Admins can add a webhook, one schedule and one email rule to the same workflow under **Workflows → workflow name → Triggers**. All four routes use the same skill, computer pool, timeout and review policy.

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

Follow the [Microsoft Graph or IMAP setup guide](docs/mail.md). Configure one or more dedicated inboxes on the server and wait for a successful check under **Settings**. Choose **Add email rule**, select an inbox, enter an exact sender and an optional subject substring, then select a fixed input or the normalized subject.

For a first test, configure an authorized test sender, the subject filter `[Docs]` and fixed input `Read the title`. After saving the rule, deliver a matching test message and verify the input of the resulting run under **Runs**. A message without `[Docs]` should produce no run.

The server checks for new mail about once per minute. Rules ignore historical messages. Sender and subject matching ignores case. Bodies and attachments are excluded. Sender addresses can be spoofed. Restrict delivery at the mail gateway and treat subject text as untrusted input.

## Enterprise deployment

### Access and identity

| Role | Permissions |
| --- | --- |
| Viewer | Read computers, skills, workflows, all run inputs and results |
| Operator | Viewer access plus start and cancel runs |
| Admin | Manage users, devices, skills, workflows, triggers and reviews. Read audit history. |

Create individual accounts under **Users**. Role changes and disabling a user invalidate that user's sessions. Keep a separate local administrator account for recovery. To use **Microsoft Entra ID** or another OIDC issuer, register the web callback `/api/sso/callback` and follow the [SSO guide](docs/sso.md). The default required app role is `Relaydesk.User`. New identities start as Viewers. Mail access uses separate credentials.

### Before connecting business applications

- [ ] Use a dedicated hostname, trusted HTTPS certificate and private network access. Set `COOKIE_SECURE=true`. Keep PostgreSQL private. See the [reverse proxy example](docs/operations.md#https-and-credentials).
- [ ] Separate organizations or teams that must not see each other's inputs and results. Each deployment supports one trusted issuer and [multiple monitored inboxes](docs/mail.md#multiple-inboxes). Each workflow can monitor one inbox.
- [ ] Give each execution session a distinct token, a low-privilege account and restricted network access. Never share an interactive desktop during automation.
- [ ] Agree which data may appear in screenshots, go to OpenAI, and persist in results, logs and backups. Set retention and spending limits.
- [ ] Test user revocation, expired leases, duplicate webhook delivery, recovery after a partial write and the actual business success criteria.
- [ ] Test backup restoration and representative load. Power management requires a separate host agent. The default deployment does not provide automatic failover, VM provisioning, login or MFA handling.

## Operations

| Task | Procedure |
| --- | --- |
| Check services | `docker compose ps -a` and `curl -fsS http://127.0.0.1:8787/api/health` on the server |
| Stop and restart | `docker compose down`, then `docker compose up -d --wait`. Named volumes persist. **Do not use `down -v` on a deployment you intend to keep.** |
| Upgrade | Follow the [v0.1.0 to v0.2.0 upgrade and rollback guide](docs/operations.md#upgrade-from-v010-to-v020) before starting the new revision. |
| Scale execution | Add equivalent workers when creating or editing a workflow. Each worker handles one active job. Monitor queue age, model quotas and application licensing. |
| Manage skills | Under **Skills**, admins can create, edit or delete unused skills. Edits affect future runs of every linked workflow. Wait for queued and running jobs to finish before editing. See [SKILL.md storage](docs/operations.md#skill-files). |
| Change a pool or skill | Pausing cancels queued runs. Let active runs finish, then choose **Workflows → Edit**. Review the retained triggers and app permissions before resuming. |
| Investigate an interruption | Inspect the target before retrying. Cancellation is cooperative. A lost lease marks the outcome uncertain and does not automatically reissue the job. |
| Retrieve older events | Use the search field or page numbers in **Runs** to browse the full history. Administrators can filter, page through and export audit history in batches of 200. |

For diagnostics, backup commands and recovery steps see [Operations](docs/operations.md). For acceptance evidence and remaining platform checks see [Validation](docs/validation.md). Developers can run `make check` and `make integration` as described in the [contributor guide](AGENTS.md). Both checks run without live OpenAI credentials.

## License

Relaydesk is licensed under [Apache-2.0](LICENSE). Bundled Lucide icons have a [separate license](src/ui/LUCIDE-LICENSE.txt). Model services and target applications are supplied separately.
