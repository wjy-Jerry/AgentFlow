#!/bin/sh
set -eu
cd /agentflow-db
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv state_password AF_STATE_PASSWORD
\getenv retail_password AF_RETAIL_PASSWORD
\getenv wholesale_password AF_WHOLESALE_PASSWORD
CREATE ROLE af_state LOGIN PASSWORD :'state_password';
CREATE ROLE af_retail LOGIN PASSWORD :'retail_password';
CREATE ROLE af_wholesale LOGIN PASSWORD :'wholesale_password';
CREATE DATABASE agentflow_state OWNER af_state;
CREATE DATABASE agentflow_warehouse;
REVOKE CONNECT ON DATABASE agentflow_state FROM PUBLIC;
REVOKE CONNECT ON DATABASE agentflow_warehouse FROM PUBLIC;
GRANT CONNECT ON DATABASE agentflow_warehouse TO af_retail, af_wholesale;
\connect agentflow_warehouse
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE TEMPORARY ON DATABASE agentflow_warehouse FROM PUBLIC;
CREATE SCHEMA retail;
CREATE SCHEMA wholesale;
ALTER ROLE af_retail IN DATABASE agentflow_warehouse SET default_transaction_read_only = on;
ALTER ROLE af_wholesale IN DATABASE agentflow_warehouse SET default_transaction_read_only = on;
ALTER ROLE af_retail IN DATABASE agentflow_warehouse SET temp_file_limit = '64MB';
ALTER ROLE af_wholesale IN DATABASE agentflow_warehouse SET temp_file_limit = '64MB';
SET search_path = retail;
\set order_count 2400
\ir 002_commerce.sql
\ir 003_analytics.sql
SET search_path = wholesale;
\set order_count 600
\ir 002_commerce.sql
\ir 003_analytics.sql
GRANT USAGE ON SCHEMA retail TO af_retail;
GRANT USAGE ON SCHEMA wholesale TO af_wholesale;
GRANT SELECT ON ALL TABLES IN SCHEMA retail TO af_retail;
GRANT SELECT ON ALL TABLES IN SCHEMA wholesale TO af_wholesale;
\connect agentflow_state
SET ROLE af_state;
\ir 001_state.sql
SQL
