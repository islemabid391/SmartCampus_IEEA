#!/bin/bash
set -e
# La base ${APP_DB_NAME} est déjà créée par POSTGRES_DB (docker-compose.yml) :
# on crée seulement l'utilisateur de l'application et on lui donne la base.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<-EOSQL
    DO \$\$
    BEGIN
      IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${APP_DB_USER}') THEN
        CREATE ROLE ${APP_DB_USER} LOGIN PASSWORD '${APP_DB_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
      END IF;
    END
    \$\$;
    ALTER DATABASE ${APP_DB_NAME} OWNER TO ${APP_DB_USER};
    REVOKE ALL ON DATABASE ${APP_DB_NAME} FROM PUBLIC;
    GRANT CONNECT ON DATABASE ${APP_DB_NAME} TO ${APP_DB_USER};
EOSQL