# Required approval

An administrator can place one approval between preparation and one or more following steps. The worker keeps the same run, desktop and window while a person reviews the proposal. **Completion** can separately require review of the final result. Neither decision can reverse work that has already happened.

![Workflow with approval paths](../../apps/website/screenshots/approval-paths.jpg)

## Configure the workflow

1. Limit preparation to read-only work in a dedicated account. Keep the protected operation out of the preparation steps, expected result and trigger input. They reach Computer Use before review. Leave the selected window open and focused.
2. Select **Add required approval**. Under **Who can approve**, choose people or mapped groups with content and review access. You can assign yourself. If neither review stage has an eligible reviewer, Relaydesk blocks new runs before preparation.
3. Under **Continue workflow**, enter a step name and instructions. Use **Add step** for subsequent steps. Start by checking the target again. For a browser test, read the active tab title on example.com during preparation. After approval, verify the host and title, open Wikipedia in that same tab, then read the new title. Both phases run on a real computer and may incur model charges.
4. Choose a deadline from 1 to 1,440 minutes. Stop on timeout or escalate once to different recipients for a final window. Optional early escalators may start the second stage immediately. Automatic escalation starts at the initial deadline even when maintenance runs late. Only the new recipients can decide at stage two.
5. Under **Rejected**, choose whether the requester also sees a notice in **Approvals**. No external message is sent. Save the workflow. Removing the approval removes its following steps too.

## Review and recover

Open **Approvals → To review → Review action** or go directly to the run. Check the stage, reviewer, deadline, input, proposal, following steps, model, computer and app access.

Choose **Show screenshot** to compare the last image before the pause with **Preparation result** and **After approval**. On narrow screens the steps appear below the image. Choose **Enlarge** and then **Actual size** to inspect small text. Press Escape to return to the comparison. **Hide** removes the image. Each successful retrieval is audited. Enlarging the image reuses the same copy.

The desktop can change during the pause. Check against an independent source. Trigger text, screen content and model output are untrusted. Reject discrepancies with a reason or select **Approve & continue** and confirm. Track your own requests under **My requests**. Completed work awaiting review appears under **Result reviews**.

![A paused run awaiting a decision](../../apps/website/screenshots/approval-details.jpg)

- A manual requester, service account owner or last workflow saver for an automated trigger can act on their own request when assigned. Creation alone grants no rights. For independent review, assign other people and check group membership. Mapped groups need their own grants. Expired membership or suspension invalidates access. Overlapping group memberships may make one person eligible at both stages.
- The worker keeps sending heartbeats. During review it takes no new screenshots, sends no desktop input and requests no model decisions. The computer stays reserved. Keep the session unlocked and leave the window untouched. Both phases share the workflow decision budget and unused execution time. The review deadline runs independently.
- Workspace content readers can see the proposal, instructions and reported app paths. Only the requester and assigned decision makers with content access can retrieve the last image during active review. Full desktop mode includes the entire display. The preview is kept in bounded process memory. Eviction, restart or routing to another process can make it unavailable. Reject if you cannot verify the proposal.
- The original worker must acknowledge approval before the deadline. The server checks the lease, assignment, requester access and pinned context again. The worker verifies window focus and takes a fresh observation. A tab or document can change inside a window. Require explicit target checks in the instructions and enforce consequential decisions in the destination system.
- Rejection, cancellation, expiry or an expired waiting lease prevents continuation. A lost running lease can leave the outcome uncertain. Check the target and audit timeline before starting over. Relaydesk never transfers the paused run to another worker or retries a lost continuation automatically.

## Upgrade and rollback

Pause triggers, drain jobs, resolve pending approvals and stop agents before upgrading. Back up PostgreSQL and configuration. Deploy the console and API together. Repeatable migration 017 adds the agent capability and a partial unique index for reserved desktops. Existing agents can take ordinary work. Upgrade the worker before assigning a paused workflow.

Earlier simulations and separate desktop actions remain readable in history. New runs with those rules are blocked. Open **Required approval → Set up continuation**, replace the old instructions with reviewed live steps and save a new version. Check preparation for window-closing instructions. A deployment with the legacy `simulation_only` restriction blocks live work until an operator changes policy.

Before rollback stop triggers and workers, cancel pending requests, drain active runs, reconcile external changes and preserve audit evidence. Restore the matching pre-upgrade backup and binaries together. Do not start an old server against an outstanding continuation.

## Local validation

Run `make check`, `make test-ui` and `RELAYDESK_TEST_UI=1 make integration` with the [UI test prerequisites](../development/ui-tests.md). The disposable Compose browser test signs in, saves a rule, pauses a synthetic worker, inspects the image, approves as the requester, continues the original lease and checks the audit. No live desktop or provider is needed.
