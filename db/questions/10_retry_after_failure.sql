-- Q10. After a failed checkout, how many shoppers came back and succeeded
-- within the hour, and how long did it take them?
WITH checkouts AS (
    SELECT split_part(attributes->>'url.path', '/', 4) AS user_id,
           start_time,
           http_status_code
    FROM telemetry.spans
    WHERE service_name = 'frontend' AND kind = 'SERVER'
      AND attributes->>'url.path' LIKE '/api/checkout/%'
      AND start_time BETWEEN '2026-12-21 23:00+00' AND '2026-12-22 00:00+00'
)
SELECT count(*) AS failed_checkouts,
       count(ok.start_time) AS later_succeeded,
       date_trunc('second', avg(ok.start_time - f.start_time)) AS avg_wait
FROM checkouts f
LEFT JOIN LATERAL (
    SELECT c.start_time
    FROM checkouts c
    WHERE c.user_id = f.user_id
      AND c.start_time > f.start_time
      AND c.http_status_code = 200
    ORDER BY c.start_time
    LIMIT 1
) ok ON true
WHERE f.http_status_code >= 500;
