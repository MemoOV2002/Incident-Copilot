-- Q2. Minute by minute, when did checkout start failing and when did it recover?
-- Minutes with no traffic must show up as 0, not disappear.
WITH minutes AS (
    SELECT generate_series(
        date_trunc('minute', now() - interval '30 minutes'),
        date_trunc('minute', now()),
        interval '1 minute') AS minute
)
SELECT m.minute,
       count(s.span_id) AS requests,
       count(s.span_id) FILTER (WHERE http_status_code >= 500) AS errors
FROM minutes m
LEFT JOIN telemetry.spans s
       ON s.start_time >= m.minute
      AND s.start_time < m.minute + interval '1 minute'
      AND s.service_name = 'checkout'
      AND s.kind = 'SERVER'
GROUP BY m.minute
ORDER BY m.minute;
