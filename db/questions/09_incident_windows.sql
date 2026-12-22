-- Q9. Group checkout failures into incidents: a gap of more than 30 seconds
-- without a failure starts a new one. When did each start and end, and how big was it?
WITH failures AS (
    SELECT start_time,
           start_time - lag(start_time) OVER (ORDER BY start_time) AS gap
    FROM telemetry.spans
    WHERE service_name = 'checkout' AND kind = 'SERVER'
      AND http_status_code >= 500
      AND start_time BETWEEN '2026-12-21 23:00+00' AND '2026-12-21 23:15+00'
), numbered AS (
    SELECT start_time,
           count(*) FILTER (WHERE gap IS NULL OR gap > interval '30 seconds')
               OVER (ORDER BY start_time) AS incident
    FROM failures
)
SELECT incident,
       min(start_time) AS started,
       max(start_time) AS ended,
       count(*) AS failures
FROM numbered
GROUP BY incident
ORDER BY incident;
