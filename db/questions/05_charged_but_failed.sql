-- Q5. Which shoppers were charged for an order that failed?
-- Payment said 200, but checkout answered 5xx in the same trace.
SELECT f.start_time,
       split_part(f.attributes->>'url.path', '/', 4) AS user_id,
       (l.attributes->>'amount_cents')::int AS amount_cents,
       l.attributes->>'order_id' AS order_id
FROM telemetry.spans p
JOIN telemetry.spans c
  ON c.trace_id = p.trace_id AND c.service_name = 'checkout' AND c.kind = 'SERVER'
JOIN telemetry.spans f
  ON f.trace_id = p.trace_id AND f.service_name = 'frontend' AND f.kind = 'SERVER'
JOIN telemetry.logs l
  ON l.trace_id = p.trace_id AND l.span_id = p.span_id AND l.body LIKE 'charged order%'
WHERE p.service_name = 'payment'
  AND p.kind = 'SERVER'
  AND p.http_status_code = 200
  AND c.http_status_code >= 500
  AND p.start_time BETWEEN '2026-12-21 23:06+00' AND '2026-12-21 23:09+00'
ORDER BY f.start_time;
