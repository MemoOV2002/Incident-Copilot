-- Q1. For each service in the last 30 minutes: how many requests did it handle,
-- what percent failed (5xx), and what were its p50 and p95 latency?
SELECT service_name,
       count(*) AS requests,
       round(100.0 * count(*) FILTER (WHERE http_status_code >= 500) / count(*), 1) AS error_pct,
       round(percentile_cont(0.50) WITHIN GROUP (ORDER BY duration_ms)::numeric, 1) AS p50_ms,
       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)::numeric, 1) AS p95_ms,
       round(percentile_cont(0.99) WITHIN GROUP (ORDER BY duration_ms)::numeric, 1) AS p99_ms
FROM telemetry.spans
WHERE kind = 'SERVER'
  AND start_time > now() - interval '30 minutes'
GROUP BY service_name
ORDER BY error_pct DESC;
