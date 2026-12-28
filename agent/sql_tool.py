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
    return json.dumps(result, default=str)


if __name__ == "__main__":
    print(run_sql(sys.argv[1]))
