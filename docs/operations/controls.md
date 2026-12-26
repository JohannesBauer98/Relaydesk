# Deployment controls and recovery

Set one JSON object in the protected Compose file `.relaydesk/app.env`. Keep it identical on every replica. By default the idle timeout is 30 minutes and access reviews are due every 90 days. See [identity operations](../features/identity.md) for idle_minutes, review_days, emergency_admins and directory event delivery. Invalid keys or types stop startup. The following example blocks new desktop work until you supply approved workflow IDs.

```dotenv
RELAYDESK_CONTROLS='{"session_minutes":30,"managed_only":true,"exact_version":true,"workflows":[],"simulation_only":true,"power_enabled":false,"queue_seconds":600,"queue_limit":20,"parallel":2,"decision_cents":25}'
```

Drain leases, pause senders and timers and review outstanding approvals before changing policy. Protect and back up configuration separately. Recreate the application with `docker compose up --build -d --wait`. Confirm settings against an isolated fixture before connecting workers. No schema change is required. Roll back by draining again and restoring the previous image and configuration together. Previously redacted data requires a protected backup. Review outstanding jobs before relaxing restrictions.

## Access and desktop policy

- Set `sso_only` to true only after verifying two SSO administrators with appropriate workspace access, secure cookies, assignment and MFA at the issuer. This rejects local logins and local sessions. Keep recovery access to deployment configuration. Session lengths of 1–480 minutes apply to new sessions. Revoke existing sessions before shortening the policy or re-enabling local access.
- As a manual fallback for existing identities, run `docker compose exec -T app python -m server.operations disable "$ISSUER" "$SUBJECT"` using the exact OIDC issuer and subject. Run it from a trusted administration host. Never give an identity webhook access to the Docker socket. This disables an existing SSO identity, revokes sessions and reconciles access in one transaction. Alert on nonzero exit, including unknown accounts and loss of the last permanent workspace administrator. Reassign ownership first. Independently review timers, mailbox rules and webhooks. Directory removal alone does not invoke this command.
- Omit `workflows` for unrestricted IDs. A list restricts admission, claims, power demand and inference to those numeric IDs. An ID is stable across edits. Restrict editors and review changes. Use `managed_only` to require managed app polling. `exact_version` requires the reported agent version to match the server including patch. Version reporting is not device attestation. Validate CLI and native installations on clean accounts and stage upgrades in a separate deployment. Linux requires X11.
- The legacy `simulation_only: true` setting blocks all live workflow claims and inference. To allow reviewed live work, remove this restriction after checking the workflow allowlist. **Preparation sends screenshots and can interact with applications.** Use a dedicated read-only account, isolated desktop, approved test data and outbound network restrictions. Screen contents are not automatically redacted. Keep workflows blocked if isolation or provider approval is missing. For real effects, use destination-side approval bound to record ID, record version, parameters and a unique operation ID. On a timeout read back the destination before retry. Require stale-version rejection and duplicate suppression from that system.
- Set `power_enabled` to false to suppress new broker commands while retaining inventory and receipt reconciliation. In-flight operations can still complete. After a lost receipt inspect actual provider state, check ownership and charges, and resolve failures before enabling idle actions. Leave power disabled for shared machines.

## Admission and costs

Zero disables each limit. `queue_limit` limits new submissions per workspace, preserving keyed retries. `queue_seconds` expires ordinary queued jobs from creation, including downtime. Approval pauses keep the original lease and have a separate decision deadline. `parallel` caps running and paused jobs per workspace within the global capacity. Use a lower value than global capacity to leave room for other workspaces. Monitor skipped triggers when admission is closed.

With `decision_cents` positive, each model decision reserves a fixed number of cents against the workspace monthly budget under a database lock. Missing or exhausted budgets stop the run as uncertain before provider dispatch. Reservations reset at UTC month boundaries and persist across failed calls. The console displays actual usage estimates separately. Fixed reservations limit decision volume. Provider prices, retries and token counts vary, so enforce any contractual spending ceiling at the provider too.

## Distribution

An optional `signing_key` is the 64 hexadecimal characters of a raw Ed25519 public key. Keep private keys offline. For each prebuilt ZIP sign the UTF-8 bytes of `Relaydesk:<version>:<target>:<lowercase SHA-256 hex of ZIP>` without newline. Store the raw signature beside the archive as e.g. `windows.zip.sig`. Mount the directory read-only. Source downloads built into the image are separate. Verify OS signatures, notarization and the release inventory before approval. The server verifies prebuilt contents on listing and streams a verified snapshot on download. Allow temporary space for concurrent downloads.

## Operator jobs

Run these commands from the deployment root under a restricted operations account. Use an external scheduler that alerts on failure and missing executions.

| Frequency | Command and response |
| --- | --- |
| Every minute | `bash scripts/checks/monitor.sh` emits Prometheus text and exits nonzero for stale or missing maintenance loops, excessive queue age (default 600 seconds, set MAX_QUEUE_SECONDS), overdue schedules, imminent approvals, budget warnings, power failures and recent incident events. Route failures to on-call. Monitor offline agent count against expected fleet size. |
| At the agreed recovery interval | `BACKUP_DIR=/protected/offsite bash scripts/backup.sh` writes a logical dump, version and full audit JSONL snapshot to an existing encrypted off-host mount. Require successful completion and independent storage retention. Alert when a backup is overdue. Save `.relaydesk/` and deployment overrides (including `.env` if present) separately in protected key storage. |
| On the SIEM schedule | `docker compose exec -T app python -m server.operations export` streams a full ordered snapshot. Ingest by deployment and event ID, deduplicate and protect the destination against operator changes. Restrict access to all exported fields. |
| After retention review | `docker compose exec -T app python -m server.operations redact 90` counts up to 500 eligible records older than 90 days. Add `--apply` to irreversibly clear run input, output, error, history and approval content in that batch. Repeat until zero. Do not apply during holds. Pending, uncertain and approval-specific terminal states are excluded. Audit, backups, identities and deduplication keys remain. A redacted keyed submission cannot be matched to the original input and returns a conflict. |

For a skipped trigger, stop its source, check event history and the business system and replay only confirmed omissions. For uncertain runs stop dependent work, reconcile external records and document resolution. If a loop stalls, preserve diagnostics and check database capacity and provider connectivity before restarting.

Follow [recovery instructions](operations.md#backup-restore-and-upgrades) on an isolated host. Keep outbound effects blocked, validate keys and cursors, revoke restored sessions and reconcile work before reopening one deployment. The integration suite exercises a logical restore to a second database. Measure time and data loss separately against your objectives. For tighter objectives provision continuous recovery and failover outside this single-host stack.
