# Identity operations

Local sign-in remains available by default. Configure [optional SSO](../integrations/sso.md) in Settings. Enforce MFA for federated accounts at the issuer. Keep two independent organization administrators and permanent workspace administrators. Test recovery before enforcing SSO.

## Local sign-in and recovery

- Open **Settings → Manage MFA**, enter the current password and transfer the secret directly to an authenticator. Confirm a fresh six-digit code in the same session within ten minutes. Save the eight single-use recovery codes offline. Enrollment and removal invalidate other sessions.
- Use the next authenticator code or one recovery code with your password. To replace a lost device, use a recovery code to sign in and a different code with your password to disable MFA, then enroll again. If all factors are lost, disable the account, verify identity independently, provision a replacement and review its permissions. A password reset preserves MFA.
- After verifying the recipient, a different organization administrator can select **Users → Reset password** for an enabled local account. This immediately invalidates the password and all sessions. Deliver the code once over a verified private channel. The recipient selects **Reset password** on the sign-in page. Codes expire in 15 minutes. Issue a new code if delivery fails, the account is edited or the code expires.
- **Settings → View sessions** shows your sessions. Organization administrators can revoke any session under **Users → Sessions**. Background polling does not renew access. Interactive clients must report activity. A local session expires after 30 idle minutes by default, as does an SSO session. The absolute lifetime remains eight hours by default.

## Deployment and alerts

Merge these fields into the existing protected `.relaydesk/app.env` configuration. Replace the sample username with an actual enrolled local administrator. Recreate the application as described in [deployment controls](../operations/controls.md).

```dotenv
RELAYDESK_CONTROLS='{"idle_minutes":30,"review_days":90,"emergency_admins":["recovery-admin"]}'
```

Set `idle_minutes` to 0 to disable the idle limit or 1–480 to enforce it. Set `review_days` to 1–365. The emergency list defaults to empty. It grants no privileges and cannot override `sso_only`. Keep access to deployment configuration for recovery.

Run `scripts/checks/monitor.sh` every minute through an external scheduler. Alert on nonzero exit and missing reports. Inspect emergency sign-ins, failed attempts, account changes and directory failures in the audit log. The monitor flags these events for 15 minutes. It also flags missing, disabled, demoted or unenrolled emergency accounts and due reviews. Periodically verify actual recovery access separately.

Under **Users → Access reviews**, a different organization admin confirms each organization admin grant, direct workspace grant and group mapping. Review memberships at the issuer too. Relaydesk checks group conflicts using current cached claims only. Remove unnecessary access under Users or Members. New and changed grants require review. Overdue reviews raise alerts and do not automatically remove access.

## Directory provisioning and offboarding

Configure a trusted sender to deliver lifecycle events over HTTPS. This is a versioned webhook. A SCIM client requires an adapter. Set `RELAYDESK_DIRECTORY_TOKEN` in the protected app environment to an independent random secret of at least 32 characters and supply the same secret to the sender. Omit it to disable the endpoint. Keep headers and bodies out of logs. Rotate both ends together and retry undelivered events.

```http
PUT /api/identity/directory HTTP/1.1
Content-Type: application/json
X-Relaydesk: 1
Authorization: Bearer <directory-secret>

{"issuer":"https://issuer.example","subject":"immutable-oidc-sub","version":42,"active":false}
```

Use the exact configured issuer and OIDC subject. Increment the positive version per pair for every change. Retry with identical data until acknowledged. A new active account starts as a viewer without direct grants. SSO group mapping and first-login policy still apply. Inactive events also block unknown identities. A subsequent active event clears the directory block but leaves a disabled account disabled. Review existing direct grants before manually enabling it.

Deactivation revokes sessions and cached group claims, reconciles service accounts, cancels unauthorized queued work and pending approvals, and marks interrupted running work uncertain. Verify external effects before retrying. Review schedules, mailbox rules and independent triggers separately. A 409 for the last administrator rolls back the entire change. Escalate immediately, ensure alternative administrators, then replay. Investigate stale versions separately. Monitor the sender for missing events and reconcile against the directory regularly. Removing an issuer assignment alone sends no notification to Relaydesk.

## Upgrade and rollback

Back up PostgreSQL, configuration and the original OPENAI_STORAGE_KEY together under separate access controls. This key also protects authenticator seeds. Drain work and apply migrations 009 and 010 before serving traffic. Existing sessions start their idle clock at migration. Revoke them if required. Verify recovery, event delivery and access reviews on an isolated copy. Logical restores may cause grants to require fresh review.

For rollback isolate the service, restore the matching pre-upgrade database, key, configuration and image, invalidate all sessions and reconcile subsequent disables and credential changes. Earlier releases ignore local MFA and directory blocks. Keep access closed until equivalent protections are verified.
