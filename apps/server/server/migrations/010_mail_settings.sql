CREATE TABLE IF NOT EXISTS mail_settings(
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 revision bigint NOT NULL DEFAULT 0, encrypted_accounts bytea
);
INSERT INTO mail_settings DEFAULT VALUES ON CONFLICT DO NOTHING;
GRANT SELECT, UPDATE ON mail_settings TO rd_app;
