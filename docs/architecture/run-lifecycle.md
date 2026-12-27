# From request to result

1. API middleware checks browser write headers, body limits and content
   type. Trace middleware attaches a request ID and audits failed requests.
   Session dependencies authorize interactive requests. Agent bearer tokens
   and signed webhooks have separate verification paths.
2. Manual requests, hooks, schedules and email converge on runs/queueing.py.
   Admission reads the active skill and workflow, stores the model selection
   and handles idempotency in the caller's transaction.
3. workers/routes.py authenticates the poll and checks registration, power
   policy, active work and approved paths. It locks one eligible queued row
   with SKIP LOCKED. A transaction advisory lock serializes eligible starts
   across replicas. A fresh read counts active leases and any local decisions
   still draining after cancellation. At capacity the job remains queued.
   Otherwise runs/lifecycle.py starts the lease and records the audit.
   Running and paused rows reserve capacity across restarts until a terminal
   transition or handoff for final result review. No separate counter needs recovery.
4. runtime/lease.py on the worker renews the lease. workers/inference.py
   reserves a step, releases the connection during inference and checks the
   lease and step again before saving results. Local policy and focus checks
   run before input. Action reports advance the ordered cursor.
5. [Required approval](../features/approvals.md) pauses a capable worker after
   preparation. The original lease stays active in `awaiting_approval`. The
   worker renews it without desktop input, captures or model calls. Approval
   lets that worker request continuation before the deadline. The server
   rechecks access and the pinned context. The agent checks focus and takes
   a fresh observation. Rejection, expiry or lease loss blocks continuation.
   On explicit rejection or final timeout an opted-in rule can reserve the
   same lease for one verified window close. The reserved step token blocks
   model inference and regular completion. The original decision remains
   the run outcome even if the close fails.
6. A valid finish clears lease and history. The result is failed, succeeded
   or pending review. Only pending results can receive a completion review.
   Cancellation, expiry and revocation interrupt active work. A lost lease
   can leave uncertain side effects. Inspect the target before rerunning.

See the [wire contract](../contract.md) for request details and
[agent schemas](../../contracts/agent) for machine-readable inputs.
