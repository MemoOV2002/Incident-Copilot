"""Unit tests for convert.py: build a tiny fake OTLP request by hand,
run it through span_rows / log_rows, and check the dicts that come out."""

from datetime import datetime, timezone

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.trace.v1.trace_pb2 import Span, Status

from convert import log_rows, span_rows

TRACE_ID = bytes.fromhex("0af7651916cd43dd8448eb211c80319c")
SPAN_ID = bytes.fromhex("b7ad6b7169203331")
PARENT_ID = bytes.fromhex("00f067aa0ba902b7")

START = 1_700_000_000_000_000_000  # nanoseconds since 1970
END = START + 250_000_000           # 250 ms later


def add_attr(attributes, key, value):
    """Append one OTLP key/value pair (string or int) to an attributes list."""
    kv = attributes.add()
    kv.key = key
    if isinstance(value, int):
        kv.value.int_value = value
    else:
        kv.value.string_value = value


def make_trace_request(**span_fields):
    """One resource ("payment" service) with one span in it."""
    request = ExportTraceServiceRequest()
    resource_spans = request.resource_spans.add()
    add_attr(resource_spans.resource.attributes, "service.name", "payment")
    span = resource_spans.scope_spans.add().spans.add()
    span.trace_id = TRACE_ID
    span.span_id = SPAN_ID
    span.name = "POST /charge"
    span.kind = Span.SPAN_KIND_SERVER
    span.start_time_unix_nano = START
    span.end_time_unix_nano = END
    for key, value in span_fields.items():
        setattr(span, key, value)
    return request, span


def test_span_basic_fields():
    request, span = make_trace_request(parent_span_id=PARENT_ID)
    span.status.code = Status.STATUS_CODE_ERROR
    span.status.message = "card declined"

    rows = span_rows(request)

    assert len(rows) == 1
    row = rows[0]
    assert row["trace_id"] == TRACE_ID.hex()
    assert row["span_id"] == SPAN_ID.hex()
    assert row["parent_span_id"] == PARENT_ID.hex()
    assert row["service_name"] == "payment"
    assert row["kind"] == "SERVER"
    assert row["status_code"] == "ERROR"
    assert row["status_message"] == "card declined"
    assert row["duration_ms"] == 250
    assert row["start_time"] == datetime.fromtimestamp(START / 1e9, tz=timezone.utc)


def test_root_span_has_no_parent():
    request, _ = make_trace_request()  # no parent_span_id set
    row = span_rows(request)[0]
    assert row["parent_span_id"] is None
    assert row["status_code"] == "UNSET"


def test_http_attributes_new_names():
    request, span = make_trace_request()
    add_attr(span.attributes, "http.request.method", "POST")
    add_attr(span.attributes, "http.route", "/charge")
    add_attr(span.attributes, "http.response.status_code", 402)
    row = span_rows(request)[0]
    assert row["http_method"] == "POST"
    assert row["http_route"] == "/charge"
    assert row["http_status_code"] == 402


def test_http_attributes_old_names():
    """Older instrumentations use http.method / http.status_code."""
    request, span = make_trace_request()
    add_attr(span.attributes, "http.method", "GET")
    add_attr(span.attributes, "http.status_code", 200)
    row = span_rows(request)[0]
    assert row["http_method"] == "GET"
    assert row["http_status_code"] == 200


def test_missing_service_name_becomes_unknown():
    request = ExportTraceServiceRequest()
    request.resource_spans.add().scope_spans.add().spans.add()
    assert span_rows(request)[0]["service_name"] == "unknown"


def make_log_request():
    request = ExportLogsServiceRequest()
    resource_logs = request.resource_logs.add()
    add_attr(resource_logs.resource.attributes, "service.name", "payment")
    scope_logs = resource_logs.scope_logs.add()
    scope_logs.scope.name = "payment.charges"
    record = scope_logs.log_records.add()
    return request, record


def test_log_basic_fields():
    request, record = make_log_request()
    record.time_unix_nano = START
    record.severity_number = 13
    record.severity_text = "WARN"
    record.body.string_value = "card declined"
    record.trace_id = TRACE_ID
    record.span_id = SPAN_ID
    add_attr(record.attributes, "amount", 42)

    row = log_rows(request)[0]

    assert row["time"] == datetime.fromtimestamp(START / 1e9, tz=timezone.utc)
    assert row["service_name"] == "payment"
    assert row["severity_number"] == 13
    assert row["severity_text"] == "WARN"
    assert row["body"] == "card declined"
    assert row["trace_id"] == TRACE_ID.hex()
    assert row["span_id"] == SPAN_ID.hex()
    assert row["logger"] == "payment.charges"
    assert row["attributes"] == {"amount": 42}


def test_log_without_trace_or_time():
    """A log outside any request has no trace id, and some loggers only
    set observed_time. Empty values should become None, not ''."""
    request, record = make_log_request()
    record.observed_time_unix_nano = END
    record.body.string_value = "service started"

    row = log_rows(request)[0]

    assert row["time"] == datetime.fromtimestamp(END / 1e9, tz=timezone.utc)
    assert row["trace_id"] is None
    assert row["span_id"] is None
    assert row["severity_number"] is None
