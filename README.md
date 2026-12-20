# Relaydesk

Start a desktop task manually, on a schedule, from an incoming email or through a signed webhook. Relaydesk queues the request in PostgreSQL, assigns it to one eligible computer, records the outcome and lets a reviewer accept or reject the result. One self-hosted deployment serves one organization.

**Pilot release.** The Docker stack runs the English console, API, scheduler and database. Install a worker on each computer or VM that should execute tasks. The server does not create, power on, sign into or unlock machines. A powered-off worker can receive a queued job when it reconnects. Keep the server running to receive webhooks, check mail and dispatch schedules.

| Skill | Execution | Data sent outside the installation |
| --- | --- | --- |
| OpenAI computer use | A worker captures its target, checks requested actions, interacts with it and returns a result | The OpenAI Responses API receives instructions, input, screenshots and recent action context. The application or site also receives interactions. |
| Google search | A separate Chrome profile searches for the input and extracts up to five visible result headings and URLs | The query goes to Google. No model or Google API key is used. Consent or verification may require a person. |

OpenAI is the only model provider. A successful run means the worker returned a result. Validate business outcomes separately. **Approvals happen after execution** and cannot prevent or reverse a click.

## 1. Start the server

Use a machine with Docker, Docker Compose v2 with `--wait` support, Git and Python 3.9+ (prefer 3.12). Run these commands in a shell on the server. The examples below use macOS or Linux.

```sh
git clone https://github.com/JohannesBauer98/Relaydesk.git
cd Relaydesk
python3 scripts/init.py
# For a fresh installation only, if .env does not already exist
test -e .env || (umask 077 && cp .env.example .env)
```

For computer use, set `OPENAI_API_KEY` in the local `.env` using an editor, or inject it through the deployment environment. Use a project with access to the configured model. The default is `gpt-6.2-sol`. See [model setup, billing and privacy](docs/openai.md). A Google-only installation can leave the key blank.

```sh
docker compose up --build -d --wait
docker compose ps
curl -fsS http://127.0.0.1:8787/api/health
```

The migration job should exit with code 0. The database and app should be healthy. Open [Relaydesk](http://127.0.0.1:8787) and sign in as **admin** with the generated `BOOTSTRAP_PASSWORD` in `.relaydesk/app.env`. On macOS, copy just the password without echoing it to the terminal.

```sh
awk -F= '/^BOOTSTRAP_PASSWORD=/{printf "%s",$2}' .relaydesk/app.env | pbcopy
```

Change it under **Settings → Change password**. The bootstrap password is used only when creating the first user. Running the installer again preserves existing configuration. Do not copy the whole server directory onto a worker. Keep the ignored files private and backed up. Avoid sharing `docker compose config` output because it can include secrets.

The default console is bound to loopback. For other machines, use [the HTTPS deployment guide](docs/operations.md) first.

## 2. Connect a computer

For a first run, use Chrome installed on the same Mac as Docker. For a separate worker clone the source there and run the worker commands from that checkout. No Docker or OpenAI key is needed on that machine.

1. Open **Computers → Add computer**. Name it `Mac mini · Docs`, select **macOS** and **Browser**. Copy the token while it is displayed. It authenticates only this computer.
2. On the worker, create a Python environment. Run the following with the token on the Mac clipboard. Use the [worker guide](agent/README.md) for Windows, Linux, alternative token storage and native desktop permissions.

```sh
python3 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r agent/requirements.txt
mkdir -p .relaydesk
chmod 700 .relaydesk
(umask 077 && pbpaste > .relaydesk/agent.token)
chmod 600 .relaydesk/agent.token
```

3. Start the worker. Set `RELAYDESK_URL=https://relaydesk.example.com` in its environment if the server is remote. Leave the terminal running.

```sh
.venv-agent/bin/python -m agent --mode browser \
  --token-file .relaydesk/agent.token \
  --start-url https://docs.python.org/3/search.html
```

4. Verify **Computers** shows **Available**. The worker polls outbound every three seconds. Add `--headless` for unattended browser tasks or `--once` to exit after one job. Stop with Ctrl+C. Each job opens and closes an isolated Chrome profile. All computer-use skills on this worker start at the configured URL. Register separate workers for different targets.

## 3. Run a workflow manually

### A. Search the Python documentation with OpenAI

1. Choose **Skills → Create skill → OpenAI computer use**. Name it `Search Python documentation`. Enter the following instructions.

   > Use the search box on the official Python documentation site. Search the exact topic from the input by clicking the field, typing the topic, and pressing Enter. Read back the first search result title and its visible description. Stay on the results screen. If no results appear after one wait, stop.

2. Open **Workflows → New workflow**, choose the skill and the Mac, and set a 120-second timeout. Enable result approval if desired. Create the workflow.
3. Choose **Run** and enter `asyncio`. Watch **Runs**. Expect a result about asynchronous I/O. This is a billable test. In the pilot the Mac returned “asyncio — (Python module, in asyncio — Asynchronous I/O)” from a signed webhook in around 13 seconds. Timing and wording vary.
4. If review is enabled, an admin can open **Approvals** and approve or reject the result. The audit log records the decision.

### B. Search Google without a model

Create a **Google search** skill and a second workflow assigned to a browser worker. Use a 150-second timeout. Run with `site:python.org Python programming language`. The built-in skill always starts at Google, independent of the computer-use start URL. It returns links only when actual results are visible. A visible browser allows up to 90 seconds to respond to a prompt. A blocked or unanswered challenge fails the run. Do not automate verification challenges. This skill is best suited to attended tests.

## 4. Trigger from another system

In a workflow open **Trigger → Enable webhook**. Copy the endpoint and one-time signing secret separately. In a second terminal run the example below, replacing `1` with that workflow's actual ID. The script prompts privately for the secret or uses `RELAYDESK_WEBHOOK_SECRET`.

```sh
python3 scripts/trigger.py http://127.0.0.1:8787/api/hooks/1 asyncio --key docs-example-001
```

HTTP 202 returns the run ID. Open **Runs → Find by ID**. Repeating the same event key and input returns the same run. Use a new key for each new business event. The request input is a parameter. It does not choose the agent, instructions or allowed application.

| Request part | Value |
| --- | --- |
| Body | UTF-8 JSON, e.g. `{"input":"asyncio"}` |
| Content-Type | `application/json` |
| Idempotency-Key | Stable event ID, 1–120 ASCII letters, digits or `._:-` |
| X-Relaydesk-Timestamp | Current Unix seconds, within five minutes of the server |
| X-Relaydesk-Signature | Lowercase hex HMAC-SHA256 with the displayed secret as UTF-8 key, over `timestamp + "." + event_id + "." + raw_body` |

Sign the exact bytes you send. Use a fresh timestamp on late retries. Reusing an event ID with a different input returns 409. Rotate or disable the secret in the workflow. Systems that cannot sign requests need a trusted intermediary. See the [API contract](docs/contract.md) and [reference sender](scripts/trigger.py).

## 5. Add a recurring schedule

An admin can open **Workflows → Details → Trigger → Add schedule**. Choose a preset or a five-field cron expression, an IANA time zone and the input to submit. Save and check the next run time in the selected zone. A schedule uses the workflow's existing pool, timeout and review policy. It can coexist with email, manual and webhook triggers.

| Cron | Time zone | Effect |
| --- | --- | --- |
| `0 9 * * 1-5` | `Europe/Berlin` | Monday to Friday at 09:00 Berlin time |
| `*/15 * * * *` | `UTC` | Every 15 minutes |
| `30 7 1 * *` | `Europe/London` | At 07:30 London time on the first of each month |

The fields are minute, hour, day of month, month and day of week. The scheduler checks PostgreSQL about every three seconds. Fixed local times follow [CronSim's DST rules](https://pypi.org/project/cronsim/). In Berlin, a daily 02:30 run moves to 03:00 during the spring gap and occurs only once during the autumn overlap. Use UTC for uniform intervals.

- To try scheduling without incurring model charges, create a test workflow on an offline worker. Set `* * * * *` and check for a queued run with source `schedule` after the next minute. Pause the workflow and remove the schedule before connecting the worker.
- A server restart queues at most one overdue slot per workflow and advances to the next future slot. While the server is running, each occurrence can queue work even if all agents are offline. Monitor the queue and model budget.
- Pausing the workflow cancels queued jobs, allows active runs to finish and skips events during the pause. Editing or removing only a trigger does not cancel jobs it already submitted.

## 6. Connect email and single sign-on

These features are optional and have separate credentials. Configure them on the server, never in the worker. Use **Settings** to inspect configuration and mailbox health. Leave the issuer and mail provider empty to keep local sign-in and the existing triggers unchanged.

- **[Microsoft Entra ID or another OIDC issuer](docs/sso.md)**. Register a Web callback at `/api/sso/callback`. For a local Mac use `http://localhost:8787/api/sso/callback` and start login at that same origin. Set the issuer, client credentials and redirect URI in the ignored .env file. The default access requirement is the `Relaydesk.User` app role. First sign-in creates a Viewer. An admin grants further access in **Users**. Keep a local admin account for recovery.
- **[Microsoft 365 via Graph or an IMAP inbox over TLS](docs/mail.md)**. Configure a dedicated inbox. Wait for the first successful check under **Settings**. Open **Workflows → Details → Trigger → Add email rule**. Enter the exact sender and an optional subject substring. Choose a fixed workflow input or the normalized subject. No body or attachments are processed. From addresses alone do not authenticate senders. Use gateway controls and low-risk workflows.

Mail checks normally run once a minute. Only mail received after the rule was armed is eligible. Each workflow supports one email rule and one schedule. The server persists the mail cursor, deduplicates messages and records failed or skipped checks. A successful poll does not guarantee delivery of messages moved or removed before the check.

For an upgrade, [back up first](docs/operations.md#backup-restore-and-upgrades). Keep the existing .env and .relaydesk directory. Copy only the needed variables from [.env.example](.env.example). Run `docker compose up --build -d --wait` to apply the database migration and update the app.

## 7. Operate the installation

| Role | Access |
| --- | --- |
| Viewer | See computers, skills, workflows, all run inputs and results |
| Operator | Viewer access plus start and cancel jobs |
| Admin | Manage accounts, computers, skills, workflows, secrets, reviews and audit history |

Add individual accounts under **Users**. Role changes and disabling a user invalidate that user's sessions. There is no tenant or team separation inside one deployment. Skills and pool membership are fixed at creation. For revisions create a new skill or workflow with a new name, move webhook senders to the new endpoint and pause the old one. Pausing cancels queued jobs and lets active jobs finish.

- **Scale** by registering distinct workers with equivalent targets and selecting them in one pool. The first free eligible worker claims the job. A stopped pool leaves jobs queued. Timeouts start at claim. Do not share one token between machines.
- **Interruptions** can cause partial effects. Inspect the target system before retrying failed, cancelled or uncertain jobs. A lost lease does not automatically requeue work.
- **Stop** with `docker compose down`. The named volume persists. **Restart** with `docker compose up -d --wait`. Rebuild after code changes. Recreate the app after credential changes. Never use `down -v` on an installation you want to keep.
- **Limits** include one organization per deployment, one trusted SSO issuer, one monitored inbox, no automatic VM provisioning and no native Linux desktop control. Native Windows and macOS control is experimental.

Read [operations, backups and scaling](docs/operations.md), [platform support and tests](docs/validation.md), [agent setup](agent/README.md) and [contributor instructions](CONTRIBUTING.md). For local checks use `make check` (Docker, Python, Node.js) and `make integration` (isolated Compose project). Neither requires a live OpenAI account.

## License

Relaydesk is licensed under [Apache-2.0](LICENSE). The bundled Lucide 0.468.0 icons have a [separate license](ui/LUCIDE-LICENSE.txt). Model services, Chrome and target applications are supplied separately.
