# Install only the Relaydesk v{version} server

{instructions}

For a fresh macOS or Linux installation, check `python3 --version` (3.9+, preferably 3.12), `docker info --format '{{{{.ServerVersion}}}}'` and `docker compose up --help` for `--wait`. Confirm a free loopback port (default 8787) and a unique Compose project and directory. Stop if these overlap existing data. No OpenAI key is needed.

Check the archive against the official [SHA-256 checksums]({release}SHA256SUMS) before extraction. Stop on mismatch.

Extract the [server ZIP]({package}-source.zip) including hidden files. From the directory containing compose.yaml, verify VERSION equals {version}. Run one command at a time and stop on error.

```sh
{setup}
```

Check services (substitute the configured host port if different).

```sh
{check}
```

Expect healthy db and app, migrate exited with code 0 and API response `{{"ok":true}}`. Otherwise follow [troubleshooting]({base}troubleshooting.md).

Ask the operator to open http://127.0.0.1:8787 locally, read BOOTSTRAP_PASSWORD privately in .relaydesk/app.env, sign in as admin and use Settings → Change password. Wait for confirmation. For remote access see [configuration]({base}configuration.md). To pause this new project with approval, use `docker compose stop`. Preserve volumes and .relaydesk/.
