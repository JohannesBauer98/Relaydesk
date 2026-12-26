# Configure Relaydesk v{version}

{instructions}

1. Ask which setting to change. Identify the Compose project and confirm a maintenance window before recreating containers. Have the operator back up the database and all three private files in .relaydesk/ separately. Preserve OPENAI_STORAGE_KEY. See [backups]({docs}#updates).
2. Keep the loopback binding. For a port conflict, set RELAYDESK_PORT to a free port, e.g. 8888, in the optional .env beside compose.yaml. Preserve other settings. Shell overrides take precedence. For a custom RELAYDESK_CONFIG export the same directory for initialization and Compose. Never print resolved Compose configuration.
3. For remote desktops require a trusted [HTTPS reverse proxy]({docs}#access) and persistent COOKIE_SECURE=true. Never expose PostgreSQL. Have the operator enter an optional model key only under Settings → OpenAI. Explain screenshot sharing and API costs before enabling model use.
4. After approval apply Compose changes with `docker compose up -d --wait`. Check `docker compose ps -a` and `curl -fsS http://127.0.0.1:8888/api/health` using the selected port. Expect `{{"ok":true}}`. Verify sign-in at the intended origin and update affected desktop origins. If checks fail, restore the previous settings with approval and repeat the checks. See [troubleshooting]({base}troubleshooting.md).
