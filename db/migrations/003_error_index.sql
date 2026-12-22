-- Finds failed requests in a time range, for any service ("what is failing now?").
-- Partial: only rows with a 5xx status are indexed, so it stays tiny.
CREATE INDEX IF NOT EXISTS spans_errors_time
    ON telemetry.spans (start_time)
    WHERE http_status_code >= 500;
