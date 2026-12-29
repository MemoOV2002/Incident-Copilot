"""Incident Copilot's agent: ask a question from the terminal."""

import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime

import anthropic
from sql_tool import run_sql

MAX_STEPS = 8
LOG_FILE = os.getenv("AGENT_LOG_FILE", "agent.log")
MODEL = os.getenv("AGENT_MODEL", "qwen3:4b-instruct")
client = anthropic.Anthropic(
    base_url=os.getenv("AGENT_BASE_URL", "http://localhost:11434"),
    api_key=os.getenv("AGENT_API_KEY", "ollama"),
)

SYSTEM = """You are an on-call assistant for an online shop.
Its services are frontend, checkout, cart and payment.
Answer questions by querying Postgres with the run_sql tool. Never guess a number.

Tables:
telemetry.spans: one row per operation a service performed.
  trace_id, span_id, parent_span_id, service_name, name, kind,
  start_time, end_time, duration_ms, status_code, http_method, http_status_code
  kind is 'SERVER' when the service handled a request, and 'CLIENT' when it
  called another service. To count requests, use only kind = 'SERVER'.
telemetry.logs: one row per log line.
  time, service_name, severity_text, body, trace_id, span_id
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
    for step in range(1, MAX_STEPS + 1):
        started = time.perf_counter()
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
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
            log(run_id, "answer", step=step, text=answer)
            return answer

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                query = block.input.get("query", "")
                print(f"[step {step}] {query}")
                started = time.perf_counter()
                result = run_sql(query)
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
