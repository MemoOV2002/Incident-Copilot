-- Q4. During the slow incident, which service was slow by itself, not just waiting?
-- Self time = a server span's duration minus the outgoing calls under it.
WITH calls AS (
    SELECT trace_id, parent_span_id, sum(duration_ms) AS child_ms
    FROM telemetry.spans
    WHERE kind = 'CLIENT'
      AND start_time BETWEEN '2026-12-21 23:06+00' AND '2026-12-21 23:09+00'
    GROUP BY trace_id, parent_span_id
)
SELECT s.service_name,
       count(*) AS requests,
       round(avg(s.duration_ms)::numeric, 1) AS avg_total_ms,
       round(avg(s.duration_ms - coalesce(c.child_ms, 0))::numeric, 1) AS avg_self_ms
FROM telemetry.spans s
LEFT JOIN calls c
       ON c.trace_id = s.trace_id
      AND c.parent_span_id = s.span_id
WHERE s.kind = 'SERVER'
  AND s.start_time BETWEEN '2026-12-21 23:06+00' AND '2026-12-21 23:09+00'
GROUP BY s.service_name
ORDER BY avg_self_ms DESC;
