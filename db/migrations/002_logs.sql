-- Logs from the demo services, written by ingest/.
-- trace_id and span_id are filled in when the log was written inside a
-- request, so a log can be joined to the span that was running at the time.

CREATE TABLE IF NOT EXISTS telemetry.logs (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    time             timestamptz NOT NULL,
    service_name     text        NOT NULL,
    service_version  text,
    severity_number  smallint,
    severity_text    text,
    body             text        NOT NULL,
    trace_id         text,
    span_id          text,
    logger           text,
    attributes       jsonb       NOT NULL DEFAULT '{}',
    resource         jsonb       NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS logs_service_time
    ON telemetry.logs (service_name, time);

CREATE INDEX IF NOT EXISTS logs_trace
    ON telemetry.logs (trace_id) WHERE trace_id IS NOT NULL;
