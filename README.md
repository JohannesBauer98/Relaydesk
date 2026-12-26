# Relaydesk 0.2.4

Relaydesk is a self-hosted web console for **Computer Use Agents**. Describe a
task in plain language and choose a computer. The agent reads the screen and uses
the mouse and keyboard to work in the apps you allow.

> Compare invoice INV-2048 with purchase order PO-391. Flag any difference in the total.

The agent reads the PDF, looks up the order in your browser and reports both
amounts. Add a [required approval](docs/features/approvals.md) before marking
the invoice as reviewed. The agent pauses in the same window and continues
when an assigned reviewer approves. Relaydesk records the decision in the audit log.

[Try the invoice simulation](https://www.relaydesk.johannes-bauer.dev/en/) with sample data. No installation or API key required.

![Relaydesk invoice simulation showing a computer use agent looking up order PO-391 before comparing totals and waiting for approval](docs/assets/images/computer-use-agents.jpg)

## How it works

1. **Define a workflow.** Choose the instructions and eligible computers. Start it manually, on a schedule, by email or through a signed webhook.
2. **Run it on your desktop.** An agent on macOS, Windows or Linux (X11) picks up the task from your Docker server. You grant app access on that computer.
3. **Review the result.** Check the output and run history in the console. A review after the run cannot undo actions the agent has already taken.

**Data and costs.** Desktop runs require an OpenAI API key, which stays on your
server. The server sends screenshots, instructions, task inputs and recent
action summaries to OpenAI. API charges may apply.

## Install the server

For guided setup, copy a task and its versioned guide from
[Set up with AI](https://www.relaydesk.johannes-bauer.dev/en/docs/#ai)
or [Mit KI einrichten](https://www.relaydesk.johannes-bauer.dev/docs/#ai).
Enter credentials locally and keep them out of chat.

For a local installation, use macOS or Linux, Python 3.9+ and Docker Compose
with `--wait` support. You can explore the console without an OpenAI key.
For an existing installation, follow the [upgrade guide](docs/operations/operations.md#backup-restore-and-upgrades).

For [v0.2.4](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.4), extract `Relaydesk-v0.2.4-source.zip` or run `git switch --detach v0.2.4` in a fresh clone.
Run these commands in the directory containing `compose.yaml`.

```sh
docker compose version
python3 scripts/init.py
docker compose up --build -d --wait
docker compose ps -a
curl -fsS http://127.0.0.1:8787/api/health
```

Check that `app` and `db` are healthy, `migrate` exited with code 0 and the API
returns `{"ok":true}`.

1. Open `http://127.0.0.1:8787` on the Docker host.
2. Sign in as `admin` with the `BOOTSTRAP_PASSWORD` from `.relaydesk/app.env`.
3. Select **admin** at the bottom of the sidebar (next to the logo on small screens) and choose **Change password**. In versions without an account menu, use **Settings → Change password**.

Keep the generated `.relaydesk/` directory private. The default setup needs
no root `.env` file. To stop the server and keep the data, run `docker compose down`.

## Run your first workflow

Follow the [first workflow guide](docs/features/workflows.md) to configure
OpenAI, pair an agent and have it read the title of a sample document.
Use a dedicated test account and allow only the document viewer.

<details>
<summary>Optional example — trigger the workflow with a signed webhook</summary>

### Signed webhook

In the workflow's **Triggers** panel, choose **Enable webhook** and save the
secret. Stop eligible agents to test delivery without executing the task.
Replace the URL below with the one from the console. The sender prompts for
the secret or reads `RELAYDESK_WEBHOOK_SECRET`.

```sh
python3 scripts/trigger.py http://127.0.0.1:8787/api/hooks/1 "Read the title" --key docs-example-001
```

HTTP 202 confirms delivery. Check the run ID in **Runs** and cancel the test
before restarting agents. On retries, keep the same event ID and input and
refresh the timestamp. Changing the input for the same ID returns HTTP 409.

| Request part | Required value |
| --- | --- |
| Body | UTF-8 JSON such as `{"input":"Read the title"}` with `Content-Type: application/json` |
| `Idempotency-Key` | Stable event ID, 1–120 ASCII letters, digits or `._:-` |
| `X-Relaydesk-Timestamp` | Unix seconds within five minutes of server time |
| `X-Relaydesk-Signature` | Lowercase hex HMAC-SHA256 using the displayed UTF-8 secret and the exact bytes of `timestamp + "." + event_id + "." + raw_body` |

</details>

## Contributing

See the [contributing guide](CONTRIBUTING.md) for development checks.
Please [report security issues privately](SECURITY.md).

[Documentation](docs/README.md) · [Changelog](CHANGELOG.md) · [Apache 2.0](LICENSE)
