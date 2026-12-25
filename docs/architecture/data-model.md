# Data ownership and recovery

PostgreSQL is the source of truth. Users own sessions. Agents join workflows
through the pool table. Workflows reference instructions and optional schedules
and email rules. A non-null skills.plan identifies ordered steps owned by one
workflow. The same transaction updates the flat instructions read by workers.
Legacy standalone skills remain shareable until a workflow saves its own plan. Runs retain the initiating actor and selected model. A lease
temporarily binds one running job to one agent. Audit writes accompany the
mutation. A host manages configured power targets independently of desktop
authorization.

The schema owner runs apps/server/server/migrate.py under an advisory lock. The app uses
rd_app with limited grants. The numbered SQL files retain repeatable execution
on startup, including the existing retirement and grant steps between files.
Keep migration order explicit and test both fresh and existing volumes.

Keep API keys on the control plane. Brokers handle local provider secrets
and fixed targets. Native workers store profile credentials through OS
backends. Treat model output, screenshots and browser input as untrusted.
Review [operations](../operations/operations.md) before backup or recovery.

This reorganization changes paths only. Keep the existing volumes and
configuration for upgrades. Deploy a complete checkout including
relaydesk_client and all ui subdirectories. Roll back by restoring the
previous checkout and images with the same volumes. No down migration is
needed. Avoid mixing SQL files from different revisions.
