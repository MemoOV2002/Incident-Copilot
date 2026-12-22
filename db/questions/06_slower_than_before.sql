-- Q6. Which endpoints got slower during the slow incident?
-- Compare each endpoint's p95 before the incident with its p95 during it.
WITH windows AS (
    SELECT service_name, name,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)
               FILTER (WHERE start_time < '2026-12-21 23:03+00') AS p95_before,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)
               FILTER (WHERE start_time >= '2026-12-21 23:06+00') AS p95_during
    FROM telemetry.spans
    WHERE kind = 'SERVER'
      AND start_time BETWEEN '2026-12-21 22:52+00' AND '2026-12-21 23:09+00'
    GROUP BY service_name, name
)
SELECT service_name, name,
       round(p95_before::numeric, 1) AS p95_before,
       round(p95_during::numeric, 1) AS p95_during,
       round((p95_during / nullif(p95_before, 0))::numeric, 1) AS times_slower
FROM windows
ORDER BY times_slower DESC NULLS LAST;
