-- Q8. What were the most common warnings and errors during the incidents?
-- Ids are replaced with <id>, so the same message groups together.
SELECT service_name,
       severity_text,
       regexp_replace(body, '(ord|ch)_[0-9a-f]+', '\1_<id>', 'g') AS message,
       count(*) AS times,
       min(time) AS first_seen,
       max(time) AS last_seen
FROM telemetry.logs
WHERE severity_number >= 13
  AND time BETWEEN '2026-12-21 23:03+00' AND '2026-12-21 23:09+00'
GROUP BY service_name, severity_text, message
ORDER BY times DESC;
