"""ingest: receives spans in OTLP format and stores them in Postgres.

It answers on the same address Jaeger used (POST /v1/traces on port 4318),
so the apps only need a new OTEL_EXPORTER_OTLP_ENDPOINT, not new code.
"""

import gzip
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import (
    ExportLogsServiceRequest,
    ExportLogsServiceResponse,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from convert import log_rows, span_rows

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://copilot:copilot@localhost:5432/copilot")

COLUMNS = [
    "trace_id",
    "span_id",
    "parent_span_id",
    "service_name",
    "service_version",
    "name",
    "kind",
    "start_time",
    "end_time",
    "duration_ms",
    "status_code",
    "status_message",
    "http_method",
    "http_route",
    "http_status_code",
    "attributes",
    "resource",
]
JSON_COLUMNS = {"attributes", "resource"}

# INSERT INTO telemetry.spans (trace_id, span_id, ...) VALUES (%s, %s, ...)
# ON CONFLICT DO NOTHING: if a span arrives twice (exporters retry), skip it.
INSERT_SQL = (
    f"INSERT INTO telemetry.spans ({', '.join(COLUMNS)}) "
    f"VALUES ({', '.join(['%s'] * len(COLUMNS))}) "
    "ON CONFLICT DO NOTHING"
)

LOG_COLUMNS = [
    "time",
    "service_name",
    "service_version",
    "severity_number",
    "severity_text",
    "body",
    "trace_id",
    "span_id",
    "logger",
    "attributes",
    "resource",
]

# No ON CONFLICT here: logs have no natural key (the id is made by Postgres),
# so there's nothing to detect a duplicate with.
LOG_INSERT_SQL = (
    f"INSERT INTO telemetry.logs ({', '.join(LOG_COLUMNS)}) "
    f"VALUES ({', '.join(['%s'] * len(LOG_COLUMNS))})"
)

pool = AsyncConnectionPool(DATABASE_URL, min_size=1, max_size=4, open=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await pool.open(wait=True, timeout=30)  # on startup: connect to Postgres
    yield  # the app runs here
    await pool.close()  # on shutdown: close connections


app = FastAPI(title="ingest", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/traces")
async def receive_traces(request: Request):
    body = await request.body()
    if request.headers.get("content-encoding") == "gzip":
        body = gzip.decompress(body)  # the Collector compresses by default
    otlp_request = ExportTraceServiceRequest.FromString(body)
    rows = span_rows(otlp_request)

    values = [
        [Jsonb(row[col]) if col in JSON_COLUMNS else row[col] for col in COLUMNS] for row in rows
    ]
    if values:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.executemany(INSERT_SQL, values)

    print(f"stored {len(rows)} spans", flush=True)
    return Response(
        ExportTraceServiceResponse().SerializeToString(),
        media_type="application/x-protobuf",
    )


@app.post("/v1/logs")
async def receive_logs(request: Request):
    body = await request.body()
    if request.headers.get("content-encoding") == "gzip":
        body = gzip.decompress(body)
    otlp_request = ExportLogsServiceRequest.FromString(body)
    rows = log_rows(otlp_request)

    values = [
        [Jsonb(row[col]) if col in JSON_COLUMNS else row[col] for col in LOG_COLUMNS]
        for row in rows
    ]
    if values:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.executemany(LOG_INSERT_SQL, values)

    print(f"stored {len(rows)} logs", flush=True)
    return Response(
        ExportLogsServiceResponse().SerializeToString(),
        media_type="application/x-protobuf",
    )
