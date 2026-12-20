# OpenAI computer skills

The control plane calls the [OpenAI Responses API computer tool](https://developers.openai.com/api/docs/guides/tools-computer-use/). The separate Google skill uses Chrome directly. A successful Google run does not exercise the OpenAI adapter.

## Configure and verify

1. Use a project with permission to call a model that supports the computer tool and original-detail image input. The Compose default is [gpt-6.2-sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol). Check model availability and project usage limits before testing.
2. On the **control plane** set `OPENAI_API_KEY` and optionally `OPENAI_MODEL`. For a local checkout, put them in the ignored root `.env` with file permissions restricted to the operator. Run `docker compose up -d --force-recreate app`. Users with access to the Docker daemon can read container environment variables. For managed deployments inject credentials through your secret manager. Keep the key off the agents.
3. Start a browser agent following [the worker instructions](../agent/README.md). For a low-risk first test use `--start-url https://example.org`. Use a disposable environment without accounts, private data, or sensitive browser state.
4. Create a computer skill with these instructions. “Read the first visible sentence from the page. Return it verbatim. Do not follow links or enter any text.” Assign it to a workflow targeting only this browser agent with a 120-second timeout and result review enabled.
5. Manually run it with input `first sentence`. Inspect the result in Runs, compare it with the page and check project usage. This is a billable test. To exercise a click, use an isolated staging page with a known button that reveals a test value. Request that specific button and value, then verify the visible state independently.

## Data flow and limits

Each decision sends the skill, input, current PNG, agent feedback and up to six summaries of previous action batches to OpenAI. The first decision uses a fresh `input_image`. Subsequent decisions pair the last validated `computer_call` with its corresponding `computer_call_output` and a fresh screenshot with [original detail](https://developers.openai.com/api/docs/guides/images-vision/) and `store: false`. There is no response ID chain. After a validated batch the worker captures the changed screen and starts a new decision. Summaries omit typed text and screenshots. This design cannot reliably recall values no longer visible on screen. Run inputs and results can still contain private information. Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data/) before sending customer data. Disabling response storage does not establish zero retention.

- Maximum 30 decisions per run, eight actions in a batch, 2,048 output tokens per request. Set shorter workflow deadlines and control concurrency by limiting eligible agents. Provision project usage limits separately.
- PNG up to 4,096 pixels on each side and 8 MiB **after** base64 encoding. Prefer a 1,280 × 800 browser viewport. The worker and model must agree on screenshot coordinates.
- Supported controls include mouse movement, clicks, scrolling, printable text and individual navigation keys. Unknown actions, out-of-bounds clicks, keyboard shortcuts, pending safety checks and unconfirmed results stop execution. Do not blindly retry interrupted runs.
- The model receives instructions to avoid sensitive or consequential operations. Valid actions can still have unintended effects. Use dedicated accounts, restricted networks, disposable VMs and low-privilege applications. A reviewer approves the **reported outcome** after execution. This does not prevent or reverse clicks.
- A configured key is not a connectivity check. For 401/403 verify credentials and project permissions, for 400/404 check model support, and for 429 check usage and rate limits. API timeouts or invalid responses do not trigger automatic retries in the adapter.

## Offline check

With the server dependencies installed, run `python -m unittest discover -s tests -p test_model.py -v`. The tests replace the HTTP call and exercise decisions, refusals, malformed responses, action limits and error redaction. They do not measure live model reliability, billing or access.
