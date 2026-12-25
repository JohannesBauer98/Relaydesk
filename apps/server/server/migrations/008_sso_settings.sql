CREATE TABLE IF NOT EXISTS sso_settings (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 revision bigint NOT NULL DEFAULT 0,
 mode text NOT NULL DEFAULT 'environment' CHECK (mode IN ('environment','disabled','custom')),
 encrypted bytea,
 CHECK ((mode='custom') = (encrypted IS NOT NULL))
);
INSERT INTO sso_settings(singleton) VALUES(true) ON CONFLICT DO NOTHING;
GRANT SELECT, UPDATE ON sso_settings TO rd_app;
