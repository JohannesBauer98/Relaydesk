# Install only the Relaydesk v0.2.4 server

Confirm the target machine, installed version and requested scope. Explain the plan and ask before changes. If access or permission is missing, give the operator the next local step and wait. Never read or request secrets, environment file contents, screenshots or raw logs. Pause while the operator enters credentials locally. Do not start polling, run workflows or make paid calls. Report verified results separately from pending steps.

For a fresh macOS or Linux installation, check `python3 --version` (3.9+, preferably 3.12), `docker info --format '{{.ServerVersion}}'` and `docker compose up --help` for `--wait`. Confirm a free loopback port (default 8787) and a unique Compose project and directory. Stop if these overlap existing data. No OpenAI key is needed.

Check the archive against the official [SHA-256 checksums](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/SHA256SUMS) before extraction. Stop on mismatch.

Extract the [server ZIP](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/Relaydesk-v0.2.4-source.zip) including hidden files. From the directory containing compose.yaml, verify VERSION equals 0.2.4. Run one command at a time and stop on error.

```sh
docker compose version
python3 scripts/init.py
docker compose up --build -d --wait
```

Check services (substitute the configured host port if different).

```sh
docker compose ps -a
curl -fsS http://127.0.0.1:8787/api/health
```

Expect healthy db and app, migrate exited with code 0 and API response `{"ok":true}`. Otherwise follow [troubleshooting](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.4/troubleshooting.md).

Ask the operator to open http://127.0.0.1:8787 locally, read BOOTSTRAP_PASSWORD privately in .relaydesk/app.env, sign in as admin and use Settings → Change password. Wait for confirmation. For remote access see [configuration](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.4/configuration.md). To pause this new project with approval, use `docker compose stop`. Preserve volumes and .relaydesk/.
