# OpenAI computer skills

The control plane calls the [OpenAI Responses API computer tool](https://developers.openai.com/api/docs/guides/tools-computer-use/).

## Configure and verify

1. Use a project with permission to call a model that supports the computer tool and original-detail image input. Check model availability and project usage limits before testing.
2. Sign in as a workspace admin over HTTPS or loopback. Select the workspace and use a separate project key for each team. In **Settings → OpenAI → Edit settings**, the server automatically requests [List models](https://developers.openai.com/api/reference/resources/models/methods/list) with the saved key. For initial setup or **Replace key**, enter the proposed key and click **Load models**. This does not save the key. Choose a default model. Visibility alone does not guarantee computer use support. Saving calls [Retrieve model](https://developers.openai.com/api/reference/resources/models/methods/retrieve) with the proposed key and model. Allow model metadata reads on restricted keys. Failed checks leave the previous settings in place. This check does not exercise the Responses API or the computer tool. See [migration and key recovery](../operations/operations.md#openai-settings).
3. [Connect a desktop worker](../../apps/agent/README.md) in a dedicated session with a sample document visible. Restrict the workflow to its viewer.
4. Create a computer skill with these instructions. “Read the first visible sentence from the visible document. Return it verbatim. Do not follow links or enter any text.” Assign it to a workflow targeting only this worker with a 120-second timeout and result review enabled.
5. Run it with input `first sentence`. Compare the result in Runs with the document and check project usage. This is a billable test.

## Data flow and limits

Each decision sends the skill, input, current PNG, agent feedback and up to six summaries of previous action batches to OpenAI. The first decision uses a fresh `input_image`. Subsequent decisions pair the last validated `computer_call` with its corresponding `computer_call_output` and a fresh screenshot with [original detail](https://developers.openai.com/api/docs/guides/images-vision/) and `store: false`. There is no response ID chain. After a validated batch the worker captures the changed screen and starts a new decision. Summaries omit typed text and screenshots. This design cannot reliably recall values no longer visible on screen. Run inputs and results can still contain private information. Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data/) before sending customer data. Disabling response storage does not establish zero retention.

- During preparation the worker reports whether it opened the focused window. This does not grant permission to close it. After approval, the first decision gets a fresh image and the preparation result. Recent action summaries start again at the approval boundary. The decision budget still counts both phases.
- Direct desktop mode uses the primary display without a Relaydesk launcher. The model selects actions from fresh screenshots. The worker checks session availability, cancellation, keyboard focus and window ownership before shortcut closure. Managed mode retains the launcher and approved window capture.
- Each workflow allows 1–200 decisions per run (default 30) shared between preparation and approved execution, eight actions in a batch, 2,048 output tokens per request. Set shorter workflow deadlines and control concurrency by limiting eligible agents. Provision project usage limits separately.
- PNG up to 4,096 pixels on each side and 8 MiB **after** base64 encoding. Prefer a 1,280 × 800 window. The worker and model must agree on screenshot coordinates.
- Supported controls include mouse movement, clicks, scrolling, printable text and individual navigation keys. Updated desktop agents can advertise Command or Control with L, N, W, A, R, F and Z in any focused application available to the worker. Use shortcuts only when their effect is known. Use F for Find and Z only to undo the worker's own last edit in this run. A focus change before input triggers a fresh observation without replay, up to twice in a row. Successful app input resets this limit. To close a run-owned window after reading its contents, the model can return `RESULT: [close-window]` followed by the result. The worker verifies closure before reporting success. Unknown actions, out-of-bounds clicks, unsupported keyboard shortcuts, pending safety checks and unconfirmed results stop execution. Do not blindly retry interrupted runs.
- The model receives instructions to avoid sensitive or consequential operations. Valid actions can still have unintended effects. Use dedicated accounts, restricted networks, disposable VMs and low-privilege applications. Required approval can gate a separate task. Completion review covers the **reported outcome** after execution. This does not prevent or reverse clicks.
- A configured key is not a connectivity check. For 401/403 verify credentials and project permissions, for 400/404 check model support, and for 429 check usage and rate limits. API timeouts or invalid responses do not trigger automatic retries in the adapter.

## Offline check

With the editable project and server dependencies installed, run `python -m unittest discover -s tests -p test_model.py -v`. The tests replace the HTTP call and exercise decisions, refusals, malformed responses, action limits and error redaction. They do not measure live model reliability, billing or access.

## Where the model call runs

The scheduler assigns a job to a machine. The agent owns the local control loop. It captures the current screen and sends it to the API with its short-lived run lease. Relaydesk checks the lease, constructs the model request, validates the response, checks the lease again and records the step. The worker validates the proposed input against the local target before acting. Trigger processing, queuing and approvals do not depend on the model.

The pilot keeps the OpenAI project key on the server. A direct agent connection could reduce network transit for computers far from the server and keep screenshot payloads away from the central application. It would also require credential distribution, provider access at each site and a way to enforce spend, revocation and model policy outside a central service. It does not in itself reduce the number of screenshots, model calls or billed tokens.

A loopback measurement on the development Mac compared two sizes of synthetic PNG. The installed Python agent sent 25 sequential step requests per size to a separate Docker deployment with PostgreSQL and an in-process stub replacing the upstream OpenAI HTTP call. Timing began before base64 encoding and ended after parsing the decision. It included local HTTP, leases, request and image validation, database writes and audit. It excluded capture, real upstream transfer, inference and UI input.

| PNG size | Median local step | 95th percentile |
| --- | ---: | ---: |
| 197,140 bytes | 4.41 ms | 5.39 ms |
| 788,094 bytes | 9.33 ms | 9.96 ms |

This is an isolated local measurement, not an estimate of end-to-end inference latency or the exact savings from a direct client. For distributed sites measure agent-to-server upload time, queue wait and upstream decision latency separately at real concurrency. If transit dominates, consider a managed per-site inference gateway with central job control. If small deterministic operations dominate, use a constrained local skill to avoid unnecessary model steps.

## Reading an OpenAI trace

Open **OpenAI requests** in a run or the administrator audit log. Each validated outbound attempt creates `openai.requested` just before the POST. Expand it for a redacted structural preview of the Responses request. A start record alone cannot prove delivery. Match `openai.completed` or `openai.failed` by Relaydesk request ID. The outcome includes elapsed milliseconds, HTTP status, upstream request and response IDs and input, output and total tokens when available. Missing usage is unknown. A response with HTTP 200 can still fail decision validation. Local validation errors before sending produce no provider attempt.

The preview omits headers, image bytes, text content, action arguments and model output. A completed decision records the proposed action types or a result indicator. Compare with `run.step` and `action.started`, `action.completed` or `action.failed` to investigate actual execution. A late response remains visible even if lease validation prevents dispatch.

## Failure codes

When blocked, the model should return exactly `BLOCKED: <code>`. The server
accepts only the following model observations. They explain why the model
stopped. They do not prove what the target application did.

| Code | Observation |
| --- | --- |
| `HEADING_NOT_VISIBLE` | The required heading was not visible. |
| `WINDOW_NOT_VERIFIED` | The run could not establish window ownership. The server and agent can also report this when preventing closure. |
| `SITE_NOT_VERIFIED` | The intended site could not be verified. |
| `WARNING_VISIBLE` | The application showed a warning. |
| `TARGET_NOT_VISIBLE` | The required item was not visible. |
| `MODEL_BLOCKED` | The model stopped without a recognized reason. |

Bare `BLOCKED`, unknown codes and explanations following `BLOCKED:` use
`MODEL_BLOCKED`. On the initial launcher screen a missing selection keeps
the specific `APP_NOT_SELECTED` error. A refusal is `MODEL_REFUSED`.
Only static messages and recognized codes enter the error and audit data.
No free-form blocker explanation, refusal text or screenshot is retained.

The adapter distinguishes `INVALID_RESULT`, `INVALID_DECISION`,
`INCOMPLETE_DECISION`, `SAFETY_CHECK`, `UNSUPPORTED_ACTION` and the general
`MODEL_ERROR` from `RATE_LIMIT`, `PROVIDER_TIMEOUT` and `PROVIDER_FAILED`.
The server can also report `STEP_LIMIT_REACHED`, `PREPARATION_CHANGED`
or `AGENT_FAILED`. The latter retains the worker's message on the run
without copying that text to the audit stream.

## Estimated API cost

Run details sums token costs across all recorded OpenAI attempts before rounding to four decimal places in USD. Expand a timeline outcome to see input and output costs. Failed decisions with reported usage count too. A dash means no calls, an unfinished attempt, missing usage, an older trace or an unsupported price.

New outcome details can include `cached_input_tokens` and `estimated_cost_usd` with numeric `input` and `output` amounts. The server snapshots [standard token prices](https://developers.openai.com/api/docs/pricing) from `apps/server/server/integrations/openai/pricing.py` at request time. Requests above 272,000 input tokens use long-context rates. Unreported cache hits count as regular input. Special pricing, separate fees and discounts can change the invoice. Existing events remain unchanged. No schema migration is required and older clients can ignore the extra fields.
