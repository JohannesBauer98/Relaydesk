# Troubleshoot Relaydesk v{version}

{instructions}

Identify the last successful step, OS, project and version. Check the actual port. On the server run only these read-only checks first.

```sh
{check}
```

- No response: check Docker availability and port mapping. Expect db and app healthy and migrate exited with code 0. If migration failed, stop and have the operator inspect [diagnostics]({docs}#help) privately. Never reset volumes or regenerate keys.
- Healthy API but sign-in fails: check the HTTPS origin and secure cookies. BOOTSTRAP_PASSWORD cannot reset an existing account.
- Verification denied: check the origin, OS and registration. Replace mismatched builds as a unit. Ask the operator to handle token replacement privately. Never bypass TLS or broaden app access.
- Interrupted setup: inspect current state before resuming the first incomplete step. Preserve data. For an approved pause of a new installation use `docker compose stop`. Repeat the failed check and report remaining blockers.
