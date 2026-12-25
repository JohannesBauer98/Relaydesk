CREATE TABLE IF NOT EXISTS schedules(
 workflow_id int PRIMARY KEY REFERENCES workflows,
 cron text NOT NULL, timezone text NOT NULL, input text NOT NULL,
 next_at timestamptz NOT NULL, error text
);
CREATE INDEX IF NOT EXISTS schedules_due ON schedules(next_at);
CREATE TABLE IF NOT EXISTS email_rules(
 workflow_id int PRIMARY KEY REFERENCES workflows,
 mailbox text NOT NULL, sender text NOT NULL, subject text NOT NULL,
 input_mode text NOT NULL CHECK(input_mode IN ('fixed','subject')),
 input text NOT NULL, armed_at timestamptz NOT NULL DEFAULT now(), error text
);
CREATE INDEX IF NOT EXISTS email_senders ON email_rules(mailbox,sender);
-- A shared cursor avoids making one provider request per rule or API replica.
CREATE TABLE IF NOT EXISTS mail_feed(
 mailbox text PRIMARY KEY, cursor jsonb, next_at timestamptz NOT NULL DEFAULT now(),
 checked_at timestamptz, lease text, error text
);
-- Preserve the existing cursor when upgrading a single-inbox installation.
ALTER TABLE mail_feed DROP COLUMN IF EXISTS singleton;
DELETE FROM mail_feed WHERE mailbox IS NULL;
ALTER TABLE mail_feed ALTER COLUMN mailbox SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS mail_feed_pkey ON mail_feed(mailbox);
GRANT SELECT, INSERT, UPDATE, DELETE ON schedules,email_rules TO rd_app;
GRANT SELECT, INSERT, UPDATE ON mail_feed TO rd_app;
