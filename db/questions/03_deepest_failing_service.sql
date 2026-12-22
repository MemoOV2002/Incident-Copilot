-- Q3. When one request fails in several services, which service failed first,
-- i.e. a failing SERVER span with no failing SERVER span below it?
WITH failed AS (
    SELECT trace_id, span_id, parent_span_id, service_name, http_status_code
    FROM telemetry.spans
    WHERE kind = 'SERVER'
      AND http_status_code >= 500
      AND start_time > now() - interval '2 hours'
)
SELECT f.service_name, f.http_status_code, count(*) AS root_failures
FROM failed f
WHERE NOT EXISTS (
    SELECT 1
    FROM telemetry.spans client
    JOIN failed below
      ON below.trace_id = client.trace_id
     AND below.parent_span_id = client.span_id
    WHERE client.trace_id = f.trace_id
      AND client.parent_span_id = f.span_id
)
GROUP BY f.service_name, f.http_status_code
ORDER BY root_failures DESC;
