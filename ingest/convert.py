"""Turn an OTLP trace request (protobuf) into a list of plain dicts,
one per span, with keys that match the columns of telemetry.spans."""

from datetime import UTC, datetime

from opentelemetry.proto.trace.v1.trace_pb2 import Span, Status

KIND_NAMES = {
    Span.SPAN_KIND_UNSPECIFIED: "UNSPECIFIED",
    Span.SPAN_KIND_INTERNAL: "INTERNAL",
    Span.SPAN_KIND_SERVER: "SERVER",
    Span.SPAN_KIND_CLIENT: "CLIENT",
    Span.SPAN_KIND_PRODUCER: "PRODUCER",
    Span.SPAN_KIND_CONSUMER: "CONSUMER",
}
STATUS_NAMES = {
    Status.STATUS_CODE_UNSET: "UNSET",
    Status.STATUS_CODE_OK: "OK",
    Status.STATUS_CODE_ERROR: "ERROR",
}


def value_of(v):
    """Unwrap an OTLP AnyValue (string, int, list, ...) into a plain Python value."""
    which = v.WhichOneof("value")
    if which is None:
        return None
    if which == "array_value":
        return [value_of(x) for x in v.array_value.values]
    if which == "kvlist_value":
        return attrs_to_dict(v.kvlist_value.values)
    if which == "bytes_value":
        return v.bytes_value.hex()
    return getattr(v, which)


def attrs_to_dict(key_values):
    """OTLP sends attributes as a list of key/value pairs; we want a dict."""
    return {kv.key: value_of(kv.value) for kv in key_values}


def to_time(nanos):
    """OTLP times are nanoseconds since 1970; Postgres wants a datetime."""
    return datetime.fromtimestamp(nanos / 1e9, tz=UTC)


def first(attrs, *keys):
    """Return the first key that is set. Attribute names changed between
    OTel versions (http.status_code became http.response.status_code), so
    we accept both."""
    for key in keys:
        if attrs.get(key) is not None:
            return attrs[key]
    return None


def span_rows(request):
    rows = []
    for resource_spans in request.resource_spans:
        resource = attrs_to_dict(resource_spans.resource.attributes)
        for scope_spans in resource_spans.scope_spans:
            for span in scope_spans.spans:
                attrs = attrs_to_dict(span.attributes)
                http_status = first(attrs, "http.response.status_code", "http.status_code")
                rows.append(
                    {
                        "trace_id": span.trace_id.hex(),
                        "span_id": span.span_id.hex(),
                        "parent_span_id": span.parent_span_id.hex() or None,
                        "service_name": resource.get("service.name", "unknown"),
                        "service_version": resource.get("service.version"),
                        "name": span.name,
                        "kind": KIND_NAMES.get(span.kind, "UNSPECIFIED"),
                        "start_time": to_time(span.start_time_unix_nano),
                        "end_time": to_time(span.end_time_unix_nano),
                        "duration_ms": (span.end_time_unix_nano - span.start_time_unix_nano) / 1e6,
                        "status_code": STATUS_NAMES.get(span.status.code, "UNSET"),
                        "status_message": span.status.message or None,
                        "http_method": first(attrs, "http.request.method", "http.method"),
                        "http_route": attrs.get("http.route"),
                        "http_status_code": int(http_status) if http_status is not None else None,
                        "attributes": attrs,
                        "resource": resource,
                    }
                )
    return rows


def log_rows(request):
    """Same idea as span_rows, for an OTLP logs request: one dict per log
    record, with keys that match the columns of telemetry.logs."""
    rows = []
    for resource_logs in request.resource_logs:
        resource = attrs_to_dict(resource_logs.resource.attributes)
        for scope_logs in resource_logs.scope_logs:
            for record in scope_logs.log_records:
                body = value_of(record.body)
                # Some loggers only set observed_time (when the SDK saw the
                # log), not time (when it happened). Use whichever is there.
                nanos = record.time_unix_nano or record.observed_time_unix_nano
                rows.append(
                    {
                        "time": to_time(nanos),
                        "service_name": resource.get("service.name", "unknown"),
                        "service_version": resource.get("service.version"),
                        "severity_number": record.severity_number or None,
                        "severity_text": record.severity_text or None,
                        "body": body if isinstance(body, str) else str(body),
                        "trace_id": record.trace_id.hex() or None,
                        "span_id": record.span_id.hex() or None,
                        "logger": scope_logs.scope.name or None,
                        "attributes": attrs_to_dict(record.attributes),
                        "resource": resource,
                    }
                )
    return rows
