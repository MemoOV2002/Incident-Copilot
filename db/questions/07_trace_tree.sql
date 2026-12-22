-- Q7. Show the slowest checkout of the slow incident as an indented tree,
-- like Jaeger does.
WITH RECURSIVE slowest AS (
    SELECT trace_id
    FROM telemetry.spans
    WHERE service_name = 'checkout' AND kind = 'SERVER'
      AND start_time BETWEEN '2026-12-21 23:06+00' AND '2026-12-21 23:09+00'
    ORDER BY duration_ms DESC
    LIMIT 1
), tree AS (
    -- Start: the top span, the one nobody called.
    SELECT s.*, 0 AS depth, ARRAY[s.start_time] AS path
    FROM telemetry.spans s
    JOIN slowest USING (trace_id)
    WHERE s.parent_span_id IS null

    UNION ALL

    -- Repeat: find the children of the spans found so far.
    SELECT s.*, t.depth + 1, t.path || s.start_time
    FROM telemetry.spans s
    JOIN tree t
      ON s.trace_id = t.trace_id
     AND s.parent_span_id = t.span_id
)
SELECT repeat('  ', depth) || service_name || ' ' || name AS span,
       kind, http_status_code, round(duration_ms::numeric, 1) AS ms
FROM tree
ORDER BY path;
