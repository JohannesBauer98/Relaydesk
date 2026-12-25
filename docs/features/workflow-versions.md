# Workflow versions and rollback

Open **Workflows → workflow name → Version history** as a workspace administrator. Each saved definition starts at v1. After changing a workflow, use **Change note** to explain why. Saving an identical definition adds no entry. Editing a shared skill records the new instructions on each affected workflow. Removing a computer records the changed assignment. Pausing and resuming alone do not add versions.

## Compare

1. Save or discard local edits. Select **View** for the current snapshot or **Compare** beside an older one. Use **Show older versions** to load earlier entries.
2. Select either version in the comparison. The left column shows the starting point and the right column shows the proposed values. Expand unchanged fields to inspect them too. Steps are matched by position, so moving a step can affect several rows.
3. To restore, choose the current version on the left. Check the right version's instructions, expected result, timeout, step and loop limits, result review and required approval. Check for removed approval requirements and different reviewers. The restoring administrator becomes the author of the restored approval rule.

## Restore

Finish or cancel queued work, running jobs and outstanding action approvals first. Check for partial external effects before proceeding. Choose **Restore**, enter a reason and confirm. Relaydesk rechecks the current version, idle state, computer eligibility, platform restrictions and reviewer eligibility. If someone else changed the definition, refresh and compare again.

Restoring v7 while v8 is current creates v9 and pauses the workflow. The previous versions remain available. A shared skill becomes an independent workflow plan on restore. Recorded computer IDs are informational. Current assignments, desktop restrictions, schedules, inbound triggers, credentials, permissions and workspace model stay in place. If a name is taken or a required reviewer or machine is unavailable, resolve the conflict before retrying.

Review the new version and current triggers before selecting **Resume workflow**. A restore does not rerun past jobs or undo external effects. New runs record the version at admission. Run details and history show this number even after later changes. Runs created before the upgrade have no reliable historical version and keep that field empty.

## Operations

Keep credentials out of instructions, comments and restore reasons. Definition snapshots contain workflow content. Restore reasons and change notes also appear in audit details. Treat the database and backups accordingly. History is append-only for the application role. Deleting a workflow hides its history and retains snapshots for provenance. There is no automatic version pruning.

Before upgrading, drain work and back up the database, skill exports and protected configuration. Migration 013 snapshots existing live definitions once. Verify the initial versions and a paused restore in isolation. For a server downgrade, stop writes and restore the matching pre-upgrade database, exports, configuration and image together. Preserve newer records separately for reconciliation. An older server cannot track edits in the version history.
