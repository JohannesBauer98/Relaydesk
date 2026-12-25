ALTER TABLE workflows
    ADD COLUMN IF NOT EXISTS max_steps integer NOT NULL DEFAULT 30 CHECK (max_steps BETWEEN 1 AND 200),
    ADD COLUMN IF NOT EXISTS loop_detection integer NOT NULL DEFAULT 3 CHECK (loop_detection BETWEEN 0 AND 200);
