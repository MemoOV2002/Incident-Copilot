CREATE SCHEMA IF NOT EXISTS telemetry;

CREATE TABLE IF NOT EXISTS telemetry.spans (
    trace_id          text        NOT NULL,
    span_id           text        NOT NULL,
    parent_span_id    text,
    service_name      text        NOT NULL,
    service_version   text,
    name              text        NOT NULL,
    kind              text        NOT NULL,
    start_time        timestamptz NOT NULL,
    end_time          timestamptz NOT NULL,
    duration_ms       double precision NOT NULL,
    status_code       text        NOT NULL,
    status_message    text,
    http_method       text,
    http_route        text,
    http_status_code  integer,
    attributes        jsonb       NOT NULL DEFAULT '{}',
    resource          jsonb       NOT NULL DEFAULT '{}',
    PRIMARY KEY (trace_id, span_id)
);

CREATE INDEX IF NOT EXISTS spans_service_time
    ON telemetry.spans (service_name, start_time);
    