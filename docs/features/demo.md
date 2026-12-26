# One minute in Relaydesk

This walkthrough uses synthetic screenshots of a Firefox test. Reading it requires no account or API key. Running the workflow uses a real desktop and may incur model charges.

## 1. Pause after preparation

Read the active tab title on example.com. Leave the tab open. Set a 30-minute deadline and assign yourself as reviewer. Put the navigation to Wikipedia and the final title check under **Continue workflow**.

![Workflow editor with two steps following approval](../review/approval-pause/paths-after.png)

## 2. Open the request

Open **Approvals → To review** and choose **Review action** for run #42. The same run appears under **My requests** because you started it.

![Assigned approval in the inbox](../../apps/website/screenshots/approval-inbox.jpg)

## 3. Verify and continue

Choose **Show screenshot** and compare the proposal with the tab shown before the pause. Expect **TEST-01 | example.com | Example Domain**. Reject any mismatch with a reason. Otherwise choose **Approve & continue** and confirm. Check the same run for the new Wikipedia tab title.

![Paused run with proposal and continuation instructions](../../apps/website/screenshots/approval-details.jpg)

[Configure your own approval](approvals.md) · [Install Relaydesk](../../README.md#install-the-server)
