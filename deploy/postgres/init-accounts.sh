#!/bin/bash
# Creates one database account per part, and the vector extension. The database image runs it
# once, for an empty volume. Running it again is safe, and sets the passwords again.
#
# No account can skip walls, own a table (except migration) or act as another account.
# What each may read and write comes from migrations/, and is stated in migrations/access.toml.
set -euo pipefail
: "${POSTGRES_USER:=postgres}" "${POSTGRES_DB:=$POSTGRES_USER}" # the image's own defaults

accounts=(
    front_door agent_worker tools_server action_service ingestion operator migration cleanup
)

sql() {
    psql --quiet --no-psqlrc --set ON_ERROR_STOP=1 \
        --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" "$@"
}

for account in "${accounts[@]}"; do
    variable="PENSTROKE_${account^^}_PASSWORD"
    if [[ -z "${!variable:-}" ]]; then
        echo "$variable is not set" >&2
        exit 1
    fi
done

sql <<'SQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE EXTENSION IF NOT EXISTS vector;
SQL

for account in "${accounts[@]}"; do
    # The password travels in the environment, because arguments are visible to other processes.
    sql --set name="penstroke_$account" --set variable="PENSTROKE_${account^^}_PASSWORD" <<'SQL'
\getenv password :variable
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SELECT format('CREATE ROLE %I', :'name')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'name') \gexec
ALTER ROLE :"name" LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEROLE NOCREATEDB NOREPLICATION
    PASSWORD :'password';
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'name') \gexec
GRANT USAGE ON SCHEMA public TO :"name";
SQL
done

sql <<'SQL'
GRANT CREATE ON SCHEMA public TO penstroke_migration;
SQL
