# Required approval

An administrator can add **one protected action** after the preparation steps of a workflow. The existing **Completion** review still accepts or rejects a finished result. Neither decision can reverse work that has already happened.

![Workflow with approval paths](../review/approvals/after.png)

## Configure the workflow

1. Restrict preparation to a read-only account or environment. Keep the protected operation out of the preparation steps, expected result and trigger input. They are sent to Computer Use before any review.
2. Select **Add required approval**. Choose people or mapped groups under **Who can approve** and set the first window in minutes. You can assign yourself. An active reviewer needs both content and review access. If nobody can decide at either stage, Relaydesk blocks new runs before preparation. Update the assignment or restore access to proceed.
3. Under **Approved**, enter the action name and the exact operation, including the target. For a sample invoice use **Simulation only**, “Submit transfer” and “Pay EUR 4,820.00 to Sample Ltd for INV-2048, account ending 7812.” Approval writes one local receipt per run. It never contacts a bank. Preparation still uses the normal worker and may incur model charges.
4. Under **No decision after 14 minutes**, stop or escalate once. For example, switch to Operations leads for 15 minutes. Only the new recipients can decide during the final window. Select who can escalate early, or leave this empty. Automatic escalation starts at the initial deadline even when maintenance runs late. Early escalation starts immediately. The final window always ends in a stop if unanswered.
5. Under **Rejected**, choose whether the requester also sees a notice in **Approvals**. The notice links to the rejection reason. No external message is sent. Save the workflow. Removing the gate removes the protected action too.

## Review and recover

Open **Approvals → To review** or the run itself. Check the stage, reviewer, deadline and execution mode. Select **Approve action** to open the confirmation dialog. Before confirming, compare the input, proposal, exact instructions, computer, reported access, model and deadline against an independent source. Treat worker output and trigger text as untrusted. Reject discrepancies with a reason. Check the run timeline for the actor, stage and fingerprint. Track your own open and recently closed requests under **My requests**. Your request also appears under **To review** when you can act on it. Completed work awaiting review appears under **Result reviews**.

- A manual requester, service account owner or last workflow saver for an automated trigger can decide or escalate their own request when assigned to that action at the current stage. Creating a workflow or starting a run grants no extra rights. To require a separate reviewer, assign only other people and check group membership. Rotating service credentials to a different owner cancels outstanding gated requests and marks in-flight tasks uncertain. This identifies the accountable Relaydesk principal, not the human behind an email or webhook. Reviewers and early escalators need current workspace content and review rights plus an assignment. A mapped group must grant those rights itself. Expired membership or suspension invalidates access. Overlapping group memberships can make one person eligible at both stages.
- Preparation ends the worker lease and releases capacity. Waiting consumes no execution budget. The server binds the proposal to the run, workspace, initiating identity, input, task, policy, selected computer, access settings and model. Workflow edits wait for active jobs. Cancel and prepare a new run if the bound data changes. Never reuse an earlier decision.
- **New desktop session** starts a fresh model task with the protected instructions and original input on the same registered computer. The prior model history is cleared. The worker must claim before the current approval deadline, with the remaining execution budget and valid permissions. Cancellation, disabling the workflow or revoking the computer blocks outstanding requests. A lost lease after dispatch leaves an uncertain outcome. Inspect the target before starting another run.
- A desktop task authorizes dispatch. Relaydesk cannot reliably detect a payment button, verify that an external record still matches the proposal, isolate the desktop while waiting or guarantee a single click. Even preparation might act if given write access. For real payments enforce authorization, record versions, idempotency and reconciliation at the destination. This implementation supplies no payment connector. Separate runs can duplicate an operation.

## Decision budget and results

Preparation and the approved desktop task share the workflow step budget (30 model decisions by default). With that default, if preparation uses 29 decisions, the worker can request one more. At 30 the run fails without requesting desktop approval. A simulation can still issue a receipt because it needs no further decisions. The new lease clears the result field and keeps the original proposal in the approval snapshot. If the model fails, check the error and the actual target before retrying.

## Upgrade and rollback

Back up PostgreSQL, drain runs and stop workers before upgrading the control plane. Migration 006 adds nullable workflow configuration and owner, a preparation digest, a run snapshot, an absolute deadline and a partial index. It can run repeatedly. Existing workflows have no gate. Workspace policies continue to apply. Run content readers can see the proposal, action instructions and reported app paths. Keep secrets out of these fields.

Deploy matching API and console versions together. The inbox and self-approval change requires no new migration and applies to open requests. An older server blocks self-approval and can stop a queued desktop task approved by its requester. Before rollback, pause gated workflows, cancel outstanding requests and queued resumptions, and reconcile running or uncertain work. Preserve audit evidence. Restore the matching pre-upgrade backup and binaries with workers stopped. Check for already executed work before resuming. Never let an old server claim a queued continuation.

## Local validation

Run `make check`, `make test-ui` and `RELAYDESK_TEST_UI=1 make integration` with the prerequisites in [UI tests](../development/ui-tests.md). The optional Compose browser test signs in, saves a rule, runs as a second user, simulates a worker, approves and checks the receipt and audit through the real API. The isolated suite also exercises concurrent decisions, membership loss, changed input, escalation, expiry, cancellation, model isolation, lease loss and result review. No live desktop or provider is needed.
