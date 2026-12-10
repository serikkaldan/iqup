#!/bin/sh
# Қосымшаға арналған шектеулі рөл (least privilege): тек деректерді оқу/жазу, DDL және суперпайдаланушы құқығы жоқ.
# APP_DB_USER/APP_DB_PASSWORD берілмесе, қосымша POSTGRES_USER арқылы қосылады (бұрынғы тәртіп).
set -e
if [ -z "${APP_DB_USER:-}" ] || [ -z "${APP_DB_PASSWORD:-}" ]; then
  echo "APP_DB_USER берілмеген — шектеулі рөл жасалмады"
  exit 0
fi

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v app_user="$APP_DB_USER" -v app_pass="$APP_DB_PASSWORD" -v db="$POSTGRES_DB" <<'SQL'
SELECT format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'app_user', :'app_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') \gexec
GRANT pg_monitor TO :"app_user";
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"app_user";
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app_user";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";
ALTER DATABASE :"db" SET iqup.app_role = :'app_user';
SELECT set_config('iqup.app_role', :'app_user', false);
DO $$
DECLARE s text;
BEGIN
  FOR s IN SELECT nspname FROM pg_namespace WHERE nspname LIKE 'uni\_%' LOOP
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', s, current_setting('iqup.app_role'));
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', s, current_setting('iqup.app_role'));
  END LOOP;
END $$;
SQL
echo "Шектеулі рөл жасалды: $APP_DB_USER"
