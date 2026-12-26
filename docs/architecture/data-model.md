# Data ownership and recovery

PostgreSQL is the source of truth. Users own sessions. Agents join workflows
through the pool table. Workflows reference instructions and optional schedules
and email rules. A non-null skills.plan identifies ordered steps owned by one
workflow. The same transaction updates the flat instructions read by workers.
Legacy standalone skills remain shareable until a workflow saves its own plan. Runs retain the initiating actor and selected model. A lease
temporarily binds one running or paused job to one agent. The database holds the approval
decision and deadline. The last preview image lives only in bounded process
memory and may disappear before the decision. Audit writes accompany the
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

Deploy one complete revision of the server, console and migrations. Follow
the [version-specific upgrade and rollback procedure](../operations/operations.md#upgrade-to-v025)
before changing images or restoring a database.
