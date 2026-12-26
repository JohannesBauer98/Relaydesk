-- Keep existing sign-in requirements and each user's saved factor on upgrade.
CREATE TABLE IF NOT EXISTS mfa_settings (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 enabled boolean NOT NULL DEFAULT true,
 revision bigint NOT NULL DEFAULT 0
);
INSERT INTO mfa_settings(singleton) VALUES(true) ON CONFLICT DO NOTHING;
GRANT SELECT, UPDATE ON mfa_settings TO rd_app;

-- Only sessions that skipped an enrolled factor must end on resume.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS mfa_skipped boolean NOT NULL DEFAULT false;
