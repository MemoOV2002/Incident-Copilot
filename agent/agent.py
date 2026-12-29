"""Incident Copilot's agent: ask a question from the terminal."""

import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime

import anthropic
from sql_tool import EMPTY_HINT, run_sql

MAX_STEPS = 8
MAX_NUDGES = 2
NUDGE = (
    "Your last query failed or matched nothing, so you cannot answer yet. "
    "Fix the query and run it again."
)
LOG_FILE = os.getenv("AGENT_LOG_FILE", "agent.log")
MODEL = os.getenv("AGENT_MODEL", "qwen3:4b-instruct")
MAX_TOKENS = int(os.getenv("AGENT_MAX_TOKENS", "1024"))
client = anthropic.Anthropic(
    base_url=os.getenv("AGENT_BASE_URL", "http://localhost:11434"),
    api_key=os.getenv("AGENT_API_KEY", "ollama"),
)

SYSTEM = """You are an on-call assistant for an online shop.
Answer questions by querying Postgres with the run_sql tool. Never guess a number.

A shopper's request flows: frontend -> cart, and frontend -> checkout -> cart and payment.
All spans of one request share a trace_id.

telemetry.spans: one row per operation.
  trace_id, span_id, parent_span_id, service_name, name, kind, start_time, end_time,
  duration_ms, http_method, http_status_code, attributes (jsonb)
- kind = 'SERVER': the service handled a request. Count requests with these only.
- kind = 'CLIENT': the service called another one. Its parent_span_id is the caller's
  SERVER span, and the called service's SERVER span has it as parent_span_id.
- http_status_code is the HTTP status, an integer. A failed request has >= 500.
  A successful one has 200. A checkout or charge with 402 is a declined card, not a success.
- SERVER span names: 'POST /checkout' (checkout), 'POST /charge' (payment),
  'GET /cart/{user_id}' and 'POST /cart/{user_id}/items' (cart).
  Frontend names are only 'GET' or 'POST'; its path is attributes->>'url.path',
  for example '/api/checkout/user-12' when user-12 checks out.
- Self time = a SERVER span's duration_ms minus the duration_ms of its CLIENT children.
- A failure starts in the failed service furthest down the request flow.

telemetry.logs: one row per log line.
  time, service_name, severity_number, severity_text, body, trace_id, span_id, attributes
- Warnings and errors have severity_number >= 13. severity_text differs per service.
- body can contain ids such as ord_1a2b. Remove them with regexp_replace before grouping.

Rules:
- Times are UTC. Write them as '2026-01-31 14:00+00'.
- Return summaries (count, min, max, avg), not raw rows.
- For a percentage, keep all requests in WHERE and count failures with
  count(*) FILTER (WHERE http_status_code >= 500).
- Aggregates cannot be nested. Compute one value per span in a WITH query first, then
  aggregate those values in the main query.
- To compare two time periods, use one FILTER per period, not both in WHERE.
- If a query returns no rows or zero, a filter is probably wrong. Check which values
  exist and try again before you answer.
"""

TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only Postgres SELECT query. Returns at most 50 rows as JSON.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The SQL query to run"},
            },
            "required": ["query"],
        },
    }
]


def log(run_id: str, event: str, **fields) -> None:
    entry = {"time": datetime.now(UTC).isoformat(), "run_id": run_id, "event": event, **fields}
    with open(LOG_FILE, "a") as file:
        file.write(json.dumps(entry) + "\n")


def ask(question: str) -> str:
    run_id = uuid.uuid4().hex[:8]
    log(run_id, "question", model=MODEL, text=question)
    messages = [{"role": "user", "content": question}]
    seen = set()
    nudges = 0
    bad_result = False
    for step in range(1, MAX_STEPS + 1):
        started = time.perf_counter()
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM,
            tools=TOOLS,
            messages=messages,
        )
        log(
            run_id,
            "model_call",
            step=step,
            seconds=round(time.perf_counter() - started, 2),
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
        if response.stop_reason != "tool_use":
            answer = "".join(block.text for block in response.content if block.type == "text")
            if bad_result and nudges < MAX_NUDGES:
                nudges += 1
                log(run_id, "nudge", step=step, text=answer)
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": NUDGE})
                continue
            log(run_id, "answer", step=step, text=answer)
            return answer

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                query = block.input.get("query", "")
                print(f"[step {step}] {query}")
                started = time.perf_counter()
                if query in seen:
                    result = "You already ran this exact query. Write a different one."
                else:
                    result = run_sql(query)
                    bad_result = EMPTY_HINT in result or result.startswith("SQL error")
                seen.add(query)
                log(
                    run_id,
                    "tool_call",
                    step=step,
                    seconds=round(time.perf_counter() - started, 2),
                    query=query,
                    result=result,
                )
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": result})
        messages.append({"role": "user", "content": results})
    log(run_id, "gave_up", step=MAX_STEPS)
    return f"Stopped after {MAX_STEPS} steps without an answer."


if __name__ == "__main__":
    print(ask(sys.argv[1]))

