# Single sign-on with Microsoft Entra ID

Relaydesk trusts one OpenID Connect (OIDC) issuer at a time. This guide uses a Microsoft Entra workforce tenant in the public cloud. The interactive web login uses a confidential OIDC client, authorization code flow and PKCE. It requests `openid profile`. Configure mailbox access separately. Using SSO does not authorize reading email.

## 1. Register the web app

1. An Entra administrator opens **Microsoft Entra admin center → App registrations → New registration**. Select **Accounts in this organizational directory only**. Record the **Directory (tenant) ID** and **Application (client) ID**.
2. In **Authentication**, register a **Web** redirect URI matching the public Relaydesk origin and the path `/api/sso/callback`. For example, use `https://relaydesk.example.com/api/sso/callback`. Relaydesk requests `response_type=code` and uses a GET callback. No implicit grant is needed.
3. In **Certificates & secrets** create a client secret. Save the secret **value** in a restricted secret store and record its expiry. Keep the secret on the server.
4. In **App roles**, create an enabled role with allowed member type **Users/Groups**, display name **Relaydesk access** and value `Relaydesk.User`. Under **Enterprise applications** select this application's service principal. In **Properties** set **Assignment required?** to **Yes**, then assign a test user the new app role in **Users and groups**.
5. Apply your organization's MFA and Conditional Access policies. The role above allows sign-in. New accounts have no implicit workspace grants. Only configured group mappings can grant workspace access during sign-in.

Consult Microsoft's [authorization code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow), [app role configuration](https://learn.microsoft.com/en-us/entra/identity-platform/howto-add-app-roles-in-apps) and [ID token claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference).

## 2. Configure Relaydesk

### Configure an optional provider in the console

Sign in as an organization administrator and open **Settings → Configure SSO**. Keep an enabled local organization administrator for recovery. For remote deployments first configure HTTPS and secure cookies. Choose one sign-in option.

- **Local accounts and SSO** uses the console settings immediately. Enter a recognizable provider name, issuer URL, client ID and secret value. For Microsoft Entra use `https://login.microsoftonline.com/<tenant-guid>/v2.0`. Verify the prefilled redirect URI against your registration. Leave the required claim and value at `roles` and `Relaydesk.User` for the setup above. Save checks discovery. Verify actual credentials and assignment in step 3.
- **Local accounts only** disables SSO even if an issuer is configured in the environment.
- **Use deployment settings** follows the environment described below. This is the initial mode on installation and upgrade.

Changing away from console settings removes the stored provider and secret. Every successful save ends SSO sessions, clears pending sign-ins, removes cached group evidence and reconciles work that has lost access. Local sessions remain available. Drain group-dependent work first. Leave the secret blank on later edits to keep the saved value for the same issuer and client. Supply a new value for rotation. The deployment policy `sso_only=true` locks web editing. Use the protected deployment configuration for changes to that policy.

Tenant-specific Entra issuers work directly. For another trusted OIDC issuer, the operator must first list its exact URL in the space-separated `SSO_TRUSTED_ISSUERS` in `.relaydesk/app.env` and recreate the app. An existing `SSO_ISSUER` is already trusted. This list controls which providers can be saved. Disable an existing provider in the console before removing its trust.

### Deployment configuration

Supply these variables to Compose through your deployment’s secret injection system or an optional, protected `.env` file in the project root. Replace the placeholders. Use the tenant GUID in lower case. Relaydesk rejects the Entra aliases `common`, `organizations` and `consumers`.

```dotenv
COOKIE_SECURE=true
SSO_ISSUER=https://login.microsoftonline.com/<tenant-guid>/v2.0
SSO_CLIENT_ID=<application-client-id>
SSO_CLIENT_SECRET='<client-secret-value>'
SSO_REDIRECT_URI=https://relaydesk.example.com/api/sso/callback
SSO_LABEL=Microsoft Entra ID
SSO_REQUIRED_CLAIM=roles
SSO_REQUIRED_VALUE=Relaydesk.User
SSO_ALLOW_ALL=false
```

For development on the Mac register `http://localhost:8787/api/sso/callback` as a Web redirect, set that exact `SSO_REDIRECT_URI` and use `COOKIE_SECURE=false`. Begin sign-in at `http://localhost:8787`. Switching between `localhost` and `127.0.0.1` loses the browser cookie that binds the authorization response to its original login request. For remote deployments use HTTPS with secure cookies. Keep authorization codes and callback query strings out of proxy logs.

From the repository root, initialize the installation if needed, then apply the schema and restart the app.

```sh
python3 scripts/init.py
docker compose up --build -d --wait
```

## 3. Verify access

- Keep a working local admin account. Visit `/api/sso/config` on your origin. `enabled: true` means the configuration is complete, not that the provider has authenticated a user.
- In a private browser window open the same Relaydesk origin, choose the configured sign-in provider, and sign in with the assigned test account. A new SSO account has no implicit workspace. After verifying the identity, grant access in **Members** using the username shown in **Users**.
- Test an unassigned account and a user disabled in Relaydesk. Both must be denied. Check **Audit log** for sign-in, failure or account creation events. A disabled account stays disabled on later sign-ins.
- If the provider refuses the callback, verify the registered URI, host, tenant, client secret value, clock and app role assignment. Start the flow again after five minutes. Each login transaction is single-use. Starting a second login in another tab can replace the first transaction's browser cookie.

## Identity and session behavior

Accounts are keyed by issuer and OIDC subject. A display label may include a normalized profile name and an identifier suffix. Relaydesk never links SSO accounts to local users by name or email. Changing the issuer or application can yield a new subject and a separate account. Reapprove access deliberately when migrating identities. SSO users cannot set local passwords.

Sessions expire after eight hours by default. Relaydesk sign-out ends the local session only. The identity provider may still have its own session. Provider assignments are checked on each SSO login. Removing a provider assignment does not terminate existing sessions. Disable the account in **Users** to revoke Relaydesk sessions immediately. Local accounts continue to work independently of the provider. Protect those accounts separately.

In deployment mode, rotate secrets by installing a new value and recreating the app before retiring the old value. To turn off SSO, clear `SSO_ISSUER` and recreate the app. Existing SSO sessions still need to be revoked if immediate lockout is required. This migration adds SSO columns to users, a unique identity index and an expiring login table. Existing accounts default to local. Keep a database backup when upgrading.

## Other OpenID Connect issuers

Set `SSO_ISSUER` to an exact HTTPS issuer, customize `SSO_LABEL`, and use the registered client credentials. The provider must support standard discovery, HTTPS endpoints without query parameters, RS256 ID tokens with a key ID and single audience, the S256 PKCE method, and client-secret authentication by POST or Basic. Relaydesk validates the signature against the provider keys, issuer, audience, timestamps, nonce and subject. Entra also requires the expected tenant ID.

Choose a required claim and exact, case-sensitive value returned in the ID token. A string or string array is accepted. For example, use `SSO_REQUIRED_CLAIM=groups` with `SSO_REQUIRED_VALUE` set to an assigned group ID. Missing claims fail closed. There is no directory lookup for overage claims. Only set `SSO_ALLOW_ALL=true` when every identity authorized by this issuer for this client should be allowed to sign in. This opt-in bypasses the application claim check.

## Entra groups

Configure group object IDs in the ID token for the trusted tenant. Keep the application assignment check enabled. Map a group under **Members → Entra groups** with its immutable object ID, display label and workspace role. Relaydesk matches issuer, tenant and object ID. A label never authorizes access.

A successful sign-in replaces cached group evidence. Evidence expires at the earlier of token expiry and 15 minutes after sign-in. Sign in again to renew. Missing groups and group overage do not grant rights. Limit emitted groups to those assigned to the app if needed. Relaydesk does not call Microsoft Graph to expand group membership. Separate direct grants remain effective. Use workspace suspension for immediate revocation before changing directory groups. See [workspace operations](../features/workspaces.md).


## Upgrade and rollback for console configuration

Back up PostgreSQL and the protected configuration, including runtime.env. Run the normal Compose upgrade. Repeatable migration 011 creates a single settings row and retains the current environment as the initial source. The console encrypts provider data with the existing server storage key. Restore the matching key with the database.

Before rollback, configure the previous environment explicitly, including clearing SSO_ISSUER if local-only sign-in is intended. Switch to deployment settings to clear SSO sessions and pending logins. Reinstall the previous app and console together. The old server ignores the additional table. If retained, its contents take effect on a future upgrade.
