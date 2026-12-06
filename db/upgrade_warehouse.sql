-- Run as the warehouse owner for the two bundled synthetic schemas.
BEGIN;
SET LOCAL search_path = retail;
\ir 003_analytics.sql
GRANT SELECT ON ALL TABLES IN SCHEMA retail TO af_retail;
SET LOCAL search_path = wholesale;
\ir 003_analytics.sql
GRANT SELECT ON ALL TABLES IN SCHEMA wholesale TO af_wholesale;
COMMIT;
