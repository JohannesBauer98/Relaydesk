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
   The running row reserves capacity across restarts until a terminal transition
   or review handoff. No separate counter needs recovery.
4. runtime/lease.py on the worker renews the lease. workers/inference.py
   reserves a step, releases the connection during inference and checks the
   lease and step again before saving results. Local policy and focus checks
   run before input. Action reports advance the ordered cursor.
5. A valid finish clears lease and history. The result is failed, succeeded
   or pending review. Only pending work can be approved or rejected.
   Cancellation, expiry and revocation interrupt active work. A lost lease
   can leave uncertain side effects. Inspect the target before rerunning.

See the [wire contract](../contract.md) for request details and
[agent schemas](../../contracts/agent/) for machine-readable inputs.
