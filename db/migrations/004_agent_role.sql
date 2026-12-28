-- The AI agent logs in as this user. It can read telemetry and change nothing.
-- The password is for local development only, like the one in docker-compose.yml.
CREATE ROLE agent_reader LOGIN PASSWORD 'agent_reader';

GRANT USAGE ON SCHEMA telemetry TO agent_reader;
GRANT SELECT ON telemetry.spans, telemetry.logs TO agent_reader;

ALTER ROLE agent_reader SET default_transaction_read_only = on;
ALTER ROLE agent_reader SET statement_timeout = '5s';
