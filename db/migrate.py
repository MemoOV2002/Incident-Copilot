import os
import pathlib
import time

import psycopg

URL = os.getenv("DATABASE_URL", "postgresql://copilot:copilot@localhost:5432/copilot")
MIGRATIONS = pathlib.Path(__file__).parent / "migrations"


def connect(retries: int = 30) -> psycopg.Connection:
    for attempt in range(retries):
        try:
            return psycopg.connect(URL, autocommit=True)
        except psycopg.OperationalError:
            if attempt == retries - 1:
                raise
            print("postgres not ready, retrying...", flush=True)
            time.sleep(2)


def main() -> None:
    with connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
            " name text PRIMARY KEY,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {row[0] for row in conn.execute("SELECT name FROM public.schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                print("already applied:", path.name)
                continue
            print("applying:", path.name, flush=True)
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute(
                    "INSERT INTO public.schema_migrations (name) VALUES (%s)",
                    (path.name,),
                )
        print("migrations up to date")


if __name__ == "__main__":
    main()
