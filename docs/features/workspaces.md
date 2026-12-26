# Workspace access

A deployment has one organization, a shared identity directory and separate OpenAI settings for each workspace. Use the selector below the Relaydesk logo to switch between Finance, HR and IT. Each tab keeps its workspace in the URL. A switch opens the new workspace at Workflows and discards the old in-memory snapshot.

## Set up a team

1. As an organization admin, open the workspace selector and choose **New workspace**. The creator gets an audited, permanent admin membership. Create one workspace per team.
2. Use **Users** to create installation accounts. Leave **Also grant this role in the initial workspace** unchecked for department-only users. An account with the Admin role can manage organization accounts and create workspaces. Assign workspace administrators in **Members**, independently of organization administration.
3. In **Members**, add an existing username or map an Entra group. Grant a second trusted person permanent admin access before removing your own role. Each workspace must retain a permanent, enabled and unsuspended direct admin.
4. In **Settings → OpenAI**, choose a model and enter a distinct project key for this workspace. Register dedicated computers and hosts from that workspace. Keep separate OS profiles, credentials and desktop sessions. Never register the same physical session to two teams. Local agent permissions continue to apply. A server-side registration cannot verify physical isolation.
5. Under **Members → Resources**, save reusable computer selections. Applying a pool in Workflow settings copies its current selection. Confirm the selected computers before saving. Deleting a preset leaves existing workflows unchanged. Standalone computer skills can be copied by an admin of both workspaces. Review the content first. The destination receives an independent copy. Workflow-owned plans remain private.
6. Open **Resource access** on a saved workflow to check its computers, skill and service identities before enabling a trigger. Installation mailboxes remain restricted to the initial workspace (ID 1). Webhooks and schedules inherit their workflow's workspace.
7. Set a cost center and optional monthly USD budget under **Resources**. Compare the budget with recorded input and output token estimates for the UTC month. Missing estimates are excluded. By default the budget is for reporting. When [decision reservations](../operations/controls.md#admission-and-costs) are enabled, a missing or exhausted budget stops runs before the next model call. The budget cannot cap provider billing.

## Rename a workspace

As a workspace admin, select the workspace, open **Settings → Workspace → Rename**, enter a unique name and choose **Save changes**. All members see the new name. The workspace ID, links, access and workflows stay the same. The initial workspace keeps ID 1 even if renamed. To undo a rename, save the previous name again if it is still available. No database migration is required.

## Access reviews

Membership grants read access to names, status, timestamps and other operational metadata. Keep sensitive data out of names. The built-in roles add these permissions.

| Role | Additional permissions |
| --- | --- |
| Viewer | None |
| Operator | Read run content, start workflows and cancel workspace jobs |
| Reviewer | Read content and approve or reject pending results |
| Auditor | Search and export event metadata without details |
| Admin | All of the above, full workspace configuration, membership and audit details |

Use **Roles** for custom combinations. Run and review imply content. Assign review separately to split duties. A user with both permissions can review their own result. Review occurs after desktop execution.

Effective permissions are the union of active direct and verified group grants. Suspension overrides all grants. Disabled users have no access. Organization administrators independently confirm grants under **Users → Access reviews** every 90 days by default. See [Identity operations](identity.md). Enter a duration when renewing temporary access. Leaving it blank makes the direct grant permanent. Review directory group membership in Entra.

For a transfer, choose **Suspend** and record a reason. The preview counts personal queued and running jobs at the last refresh. Queued jobs are cancelled and active leases become uncertain. Inspect the target for partial effects before retrying. Pending reviews remain available. Update upstream groups and direct grants before restoring access. For departure, disable the account in **Users** to revoke sessions across workspaces. Transfer service account ownership first. Schedules, webhooks and mailbox triggers are workflow identities and continue independently.

## Service accounts

Use **Members → Service accounts** to create a credential for a single workflow. Copy it once to a secret manager. It expires in 90 days. Rotation transfers ownership to the rotating workspace admin and immediately replaces the old token. Revocation or loss of the owner's workspace admin access disables the token. Check active jobs for partial effects. Account credentials cannot log in, read state, access results or select another workflow.

Send a JSON POST to `/api/workspaces/{workspace_id}/workflows/{workflow_id}/invoke` with `X-Relaydesk: 1`, `Authorization: Bearer <token>` and `{"input":"Sample task"}`. A successful request returns HTTP 202 with ID and status. Check Runs before retrying a request with an unknown outcome.

## Upgrade and rollback

Stop old API replicas and worker polling, drain active jobs and back up PostgreSQL, configuration and exported skills together. Never serve old and new consoles against the migrated database. Run the normal Compose migration before accepting traffic. The migration transaction assigns existing resources, users and historical events to Default (ID 1). Existing admin accounts retain organization control. Migration does not recreate removed grants on repeat runs. Existing Viewers lose access to run contents. Check role assignments and test a Viewer before resuming polling.

Keep historical runs in Default. Recreate workflows and register dedicated computers in each new workspace. Disable the old triggers before enabling replacements. Review mapped groups, service credentials and target app permissions before cutover. Roll back by stopping the service and restoring the matching pre-upgrade backup and image. Once workspaces contain new data, prefer a forward fix. Restoring a backup loses later changes. Never start the old global reader against the partitioned data.

## Console examples

The screenshots use fictional identities and offline sample data.

[Switch teams](../assets/images/workspaces/switch.jpg) · [Review members](../assets/images/workspaces/after.jpg) · [Check resources](../assets/images/workspaces/resources.jpg) · [Suspend access](../assets/images/workspaces/suspension.jpg)
