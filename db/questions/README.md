# 10 SQL questions over traces and logs

Written by hand against `telemetry.spans` and `telemetry.logs`, before building the agent.
They become its first test: in phase 2 it should answer at least 7 of the 10.

The data comes from the load generator plus two injected incidents in payment:
2 minutes of failed charges, then 2 minutes of charges that took 4 seconds.

| # | Question | SQL idea | What it showed |
|---|---|---|---|
| 1 | Error rate and latency per service? | `FILTER`, `percentile_cont` | p95 hid the slow incident (5.4 ms); p99 showed it (4008 ms) |
| 2 | When did checkout fail and recover? | `generate_series`, `LEFT JOIN` | Two incidents, 148 failed checkouts |
| 3 | Which service failed first? | `NOT EXISTS` on parent spans | Payment for 104; checkout wrongly blamed for the slow charges |
| 4 | Slow by itself, or waiting? | Self time = total minus child calls | Payment 1061 ms, checkout only 28 ms |
| 5 | Who was charged for a failed order? | Joining spans and logs | 30 charges, because payment finished after checkout timed out |
| 6 | What got slower than before? | Two time windows side by side | `POST /charge` p95 went from 3.5 to 4019 ms |
| 7 | What does the slowest trace look like? | `WITH RECURSIVE` | A child span that outlived its parent |
| 8 | Most common errors in the logs? | `regexp_replace` | Payment logged nothing for the slow charges |
| 9 | When did each incident start and end? | `lag`, running count | 115 and 33 failures |
| 10 | Did shoppers come back? | `LEFT JOIN LATERAL` | All 148 did, because the fake shoppers are picked at random |

Questions 1 to 3 look at a window before `now()`. The others use the fixed times of these incidents.

## Index notes

"Which requests failed in this time range, in any service?" was served by the index on
`(service_name, start_time)`. Without a service name, Postgres had to read almost the whole index.

Migration `003_error_index.sql` adds a partial index on `start_time` for 5xx rows only:

| | Before | After |
|---|---|---|
| Pages touched | 2,715 | 644 |
| Rows read and thrown away | 7,952 | 252 |
| Index size | 13 MB | 112 kB |

Run time with everything in memory was close (5.8 ms and 4.0 ms) and varied between runs, so
pages are the fairer comparison. The first run without the new index took 212 ms, mostly
loading data into memory.
