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
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 mailbox text, cursor jsonb, next_at timestamptz NOT NULL DEFAULT now(),
 checked_at timestamptz, lease text, error text
);
INSERT INTO mail_feed(singleton) VALUES(true) ON CONFLICT DO NOTHING;
GRANT SELECT, INSERT, UPDATE, DELETE ON schedules,email_rules TO rd_app;
GRANT SELECT, UPDATE ON mail_feed TO rd_app;
