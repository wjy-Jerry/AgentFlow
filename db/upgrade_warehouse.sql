-- Run as a database administrator for the two bundled synthetic schemas.
BEGIN;
SET LOCAL search_path = retail;
\ir 003_analytics.sql
GRANT SELECT ON ALL TABLES IN SCHEMA retail TO af_retail;
SET LOCAL search_path = wholesale;
\ir 003_analytics.sql
GRANT SELECT ON ALL TABLES IN SCHEMA wholesale TO af_wholesale;
ALTER ROLE af_retail IN DATABASE agentflow_warehouse SET temp_file_limit = '64MB';
ALTER ROLE af_wholesale IN DATABASE agentflow_warehouse SET temp_file_limit = '64MB';
COMMIT;
