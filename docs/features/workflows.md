# Your first desktop workflow

[Install the server](../../README.md#install-the-server) and sign in to the
console. In this example you will queue a task, check that it reaches the
right computer and ask an agent to read the title of a sample document.
You can also [walk through a sample approval](demo.md) without a key or a desktop.

## Configure OpenAI and test the queue

Each workspace needs a distinct server-side OpenAI API key, even for a queue check. Saving the key contacts OpenAI. Verify project access and budget first. Keep all eligible workers stopped until you have cancelled the test run so no worker can send screenshots or execute actions.

1. As a workspace admin, select the workspace and open **Settings → OpenAI → Edit settings**. Enter a project API key, click **Load models**, choose a model with computer use support and save. With a saved key the list loads automatically. Relaydesk checks model access before saving. The first successful run verifies computer use.

   ![OpenAI workspace settings with a saved key and a reloadable model list](../assets/images/dynamic-models/after.jpg)

2. Under **Computers → Add computer**, [download the agent](../operations/agents.md) and register `Docs 01` with its actual operating system. Save the one-time token privately.
3. Under **Workflows → New workflow**, enter `Test routing` as the workflow name. Name the first step `Read a document title` and enter these instructions.

   > Select the approved document viewer. Read the title of the visible document. If no document is visible, stop. Do not type, open files or follow links.

4. Find the full installation path of the document viewer on the test computer. If using the CLI, [install the worker](../../apps/agent/README.md#install-from-the-repository-root) and [preview supported apps](../../apps/agent/README.md#managed-desktop-apps) with `--managed-apps --list-desktop-apps`. The preview runs locally without claiming work.
5. Open **Workflow settings** and select `Docs 01`. Desktop permissions appear once the agent reports them. Enable result review and choose **Create workflow**.
   Use **+** between nodes to add steps before saving. To start automatically, configure **Triggers**. Relaydesk saves the workflow first, then activates each selected trigger separately. If a trigger fails, open **Triggers** on the saved workflow to review and configure it again.

6. Choose **Run** and enter `queue test`. Verify that the run is queued and cancel it. Check **Audit log** and confirm the queue is empty before starting a worker.

## Connect a worker and run the task

Use a dedicated, unlocked desktop session. Open a non-sensitive sample document in the viewer. For this walkthrough, connect `Docs 01` in managed mode using **one** of these options.

- **CLI** — [Pair the worker](../../apps/agent/README.md#pair-an-agent) and start it with [`--managed-apps --allow-app "PATH"`](../../apps/agent/README.md#managed-desktop-apps).
- **Graphical agent** — Follow the [native setup](../../apps/agent/native/README.md#connect-a-computer). Open **App access**, select **Selected apps**, choose **Verify and save**, allow the viewer in **App access**, then **Start agent**.

In **Computers → Desktop agents**, wait for `Docs 01` to report **Selected apps**. [Verify the reported viewer](#local-desktop-access) and confirm the worker is available before submitting the task.

**This run sends screenshots to OpenAI and can incur charges.** Choose **Run**, enter `Read the title` and compare the result with your sample document before approving or rejecting it under **Approvals**.
Check the decision in **Audit log**. When finished, press Ctrl+C in the CLI or choose **Stop agent** in the app.

![Sample run awaiting review with the input, result, assigned computer, timestamps and approval controls](../assets/images/review.png)

*Sample scheduled run with estimated API cost and the timeline filtered to OpenAI requests. A manual run shows the initiating user instead.*

## Choose a desktop mode

Choose the mode on the computer that runs the agent. The console shows the last mode reported when the worker polled for work. **Verify and save** checks the registration without polling, so a new worker shows **Not reported** until it starts.

| Desktop mode | Standalone CLI flag | App access |
| --- | --- | --- |
| Selected apps | `--managed-apps` | The default for new agent profiles. Choose apps locally. Only allowed paths are reported to the console. Without an allowed app the worker waits. |
| Full desktop access | `--desktop` | The model controls the full desktop from the first screenshot, including the Dock or taskbar. For restricted jobs, use a managed worker or explicit local approvals. |

![Computers showing reported desktop modes, worker availability and a host with two linked computers](../assets/images/desktop-modes/overview-after.png)

Under **Host agents**, **Desktop mode** summarizes linked workers and **Power control** lists the providers reported by the host. Admins can choose **Edit** to inspect links or **Edit → More actions** to view details, rotate tokens, change access or delete a registration.

**Saving Full desktop access clears the local profile’s grants.** The console updates on the next poll. Let active work finish and stop the agent. In the native app, open **App access → Desktop mode**, choose **Verify and save**, then **Start agent**. The saved mode also applies at login. For [CLI profiles](../../apps/agent/README.md#use-the-app-profile-from-the-cli), use `profile verify` with the console URL and `--mode managed` or `--mode desktop`, then `profile start`. When switching back to managed mode, approve the apps again.

## Local desktop access

In **Relaydesk Agent → App access**, search for supported apps and allow only those needed. In **Computers → Desktop agents → Edit → App access**, administrators can review the latest report. The console cannot grant access or change the mode.

**Upgrading from central app permissions?** Stop workers and back up the database before upgrading both sides. Central grants expire. Reapprove apps locally before resuming work. For token-file or environment-based automation, add one `--allow-app` per path. See [managed CLI examples](../../apps/agent/README.md#managed-desktop-apps) and [migration and rollback](../contract.md#managed-workers).

In the workflow editor, select a computer pool and review **Desktop permissions**. Every new workflow uses the selected computer's local permissions when it claims a job. Adding an app makes it available to all such workflows, including queued jobs. Use separate computers for different access needs. Existing workflow limits remain in effect and cannot be edited in the console. See [isolation limits](../../apps/agent/README.md#workflow-app-permissions).

![Local app switches in Relaydesk Agent](../assets/images/local-access/macos-after.png)

[Full desktop access in the agent](../assets/images/local-access/macos-full.png) · [Read-only report in the console](../assets/images/local-access/workflow-full-after.png)

## Edit a workflow

![Workflow editor showing three steps for checking the time in Berlin](../assets/images/workflow-editor-after.png)

Search by workflow, step name, trigger or mailbox and filter by active or paused status. Open a workflow and select a node on the left. Admins can edit its instructions on the right, insert actions with **+**, reorder by dragging or using the arrows, and undo the last deletion. At least one action must remain. **Edit as text** updates all actions together. Keep the separator lines between actions.

**Completion** sets the expected result and optional result review. **Workflow settings** shows the pool, app permissions, server model and timeout. Select **Save workflow** to apply changes. Trigger changes use their own confirmation dialogs. Computer Use receives the ordered preparation instructions and expected result as a single task. [Required approval](../features/approvals.md) can pause the same run before one or more following steps. Step names organize the editor. They do not execute actions or create separate checkpoints.

The trash button opens a confirmation dialog. Deletion disables the webhook and removes the schedule, email rule and computer assignments. Past runs and audit records remain available. Finish or cancel queued and running jobs before editing or deleting.

Workspace admins can open **Version history** to compare saved definitions and restore an earlier one as a new, paused version. See [Workflow versions and rollback](../features/workflow-versions.md) for what stays unchanged and how to resume safely.

## Configure triggers

Manual submission is available on every active workflow. Each successful trigger can start a new billable Computer Use run. Admins can add a webhook, one schedule and one email rule to the same workflow under **Workflows → workflow name → Triggers**. All four routes use the same steps, computer pool, timeout and review policy.

**To test delivery without executing actions**, stop all eligible workers and enable `Test routing`. Configure a trigger and confirm that a queued run appears with the expected source and input. Remove the trigger and pause the workflow to cancel queued jobs before reconnecting the workers.

For a [signed webhook](../../README.md#signed-webhook), enable the webhook in
the trigger panel and use the [reference sender](../../scripts/trigger.py).
Use a new event ID for each new request. Rotate or disable the secret in the
console when the sender changes. See the [API contract](../contract.md).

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

In the initial workspace (ID 1), open **Workflows → workflow name → Workflow settings → Triggers → Add email rule**. An organization admin can [connect Microsoft 365 or IMAP](../integrations/mail.md) here. Enter an exact sender, an optional subject substring and a fixed input or the normalized subject. Save the rule and wait for **Last checked** in the trigger panel. Each workflow keeps its own credentials and delivery cursor. Existing shared mailboxes remain selectable.

For a first test, configure an authorized test sender, the subject filter `[Docs]` and fixed input `Read the title`. After saving the rule, deliver a matching test message and verify the input of the resulting run under **Runs**. A message without `[Docs]` should produce no run.

The server checks for new mail about once per minute. Rules ignore historical messages. Sender and subject matching ignores case. Bodies and attachments are excluded. Sender addresses can be spoofed. Restrict delivery at the mail gateway and treat subject text as untrusted input.
