FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir "psycopg[binary]==3.3.10"
COPY migrate.py .
COPY migrations/ migrations/
CMD ["python", "migrate.py"]

