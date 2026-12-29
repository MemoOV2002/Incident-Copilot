"""The agent's SQL tool: run one read-only query and return the result as text."""

import json
import os
import sys

import psycopg

URL = os.getenv(
    "AGENT_DATABASE_URL",
    "postgresql://agent_reader:agent_reader@localhost:5432/copilot",
)
MAX_ROWS = 50
MAX_CHARS = 4000
EMPTY_HINT = (
    "Nothing matched. Do not answer yet. Check every date and filter for typos, "
    "remove filters you do not need, and run a corrected query."
)


def run_sql(query: str) -> str:
    try:
        with psycopg.connect(URL, connect_timeout=5) as conn:
            with conn.cursor(name="agent") as cur:
                cur.execute(query)
                rows = cur.fetchmany(MAX_ROWS + 1)
                columns = [col.name for col in cur.description]
    except psycopg.Error as error:
        return f"SQL error: {error}"

    result = {
        "columns": columns,
        "rows": rows[:MAX_ROWS],
        "truncated": len(rows) > MAX_ROWS,
    }
    if all(value in (None, 0) for row in rows for value in row):
        result["hint"] = EMPTY_HINT
    while len(json.dumps(result, default=str)) > MAX_CHARS and len(result["rows"]) > 1:
        result["rows"] = result["rows"][: len(result["rows"]) // 2]
        result["truncated"] = True
    return json.dumps(result, default=str)


if __name__ == "__main__":
    print(run_sql(sys.argv[1]))
