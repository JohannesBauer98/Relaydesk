-- Existing shared feeds have no owner. Private feeds follow the rule lifetime.
ALTER TABLE mail_feed
 ADD COLUMN IF NOT EXISTS workflow_id int UNIQUE REFERENCES email_rules(workflow_id) ON DELETE CASCADE,
 ADD COLUMN IF NOT EXISTS encrypted_connection bytea,
 ADD COLUMN IF NOT EXISTS connection_revision bigint NOT NULL DEFAULT 0;
