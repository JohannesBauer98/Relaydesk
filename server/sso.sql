-- Single issuer at runtime. Preserve past identities across provider changes.
ALTER TABLE users ADD COLUMN IF NOT EXISTS sso boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_issuer text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_subject text;
CREATE UNIQUE INDEX IF NOT EXISTS users_oidc_identity ON users(sso_issuer,sso_subject);
CREATE TABLE IF NOT EXISTS sso_logins(
    state_digest text PRIMARY KEY, browser_digest text NOT NULL,
    issuer text NOT NULL, nonce text NOT NULL, verifier text NOT NULL,
    expires timestamptz NOT NULL DEFAULT now()+interval '5 minutes'
);
CREATE INDEX IF NOT EXISTS sso_expiry ON sso_logins(expires);
GRANT SELECT, INSERT, DELETE ON sso_logins TO rd_app;
