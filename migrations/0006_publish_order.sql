-- The time of a version must be when it was saved, not when its transaction began. Publications of
-- one company wait for each other, so with this the last one to finish is also the latest.
ALTER TABLE handbook_version ALTER COLUMN published_at SET DEFAULT clock_timestamp();
