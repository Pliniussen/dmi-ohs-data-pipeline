#!/bin/sh
# Create or update grafana_reader, the read-only role Grafana connects with.
#
# PostgreSQL runs this on the first initialization of the volume. On an
# existing volume, run it once by hand (it is safe to run again):
#   docker compose exec db sh /docker-entrypoint-initdb.d/003-grafana-reader.sh
set -e

if [ -z "$GRAFANA_DB_PASSWORD" ]; then
    printf '%s\n' 'GRAFANA_DB_PASSWORD must be set.' >&2
    exit 1
fi

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set ON_ERROR_STOP=1 \
    --set db="$POSTGRES_DB" \
    --set owner="$POSTGRES_USER" \
    --set password="$GRAFANA_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE grafana_reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_reader') \gexec

ALTER ROLE grafana_reader WITH LOGIN PASSWORD :'password';
-- Dashboard queries are SQL that can be edited in Grafana, so the role can
-- only read, and a slow query is stopped instead of loading the database.
ALTER ROLE grafana_reader SET default_transaction_read_only = on;
ALTER ROLE grafana_reader SET statement_timeout = '30s';

GRANT CONNECT ON DATABASE :"db" TO grafana_reader;
GRANT USAGE ON SCHEMA public TO grafana_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO grafana_reader;
-- Tables created later by the owner are readable too.
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT SELECT ON TABLES TO grafana_reader;
SQL
