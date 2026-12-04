#!/bin/sh
# Standby: алғаш іске қосылғанда primary көшірмесін pg_basebackup арқылы алады,
# кейін hot_standby режимінде WAL ағынын үздіксіз қабылдайды (Lab 10).
set -e

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  mkdir -p "$PGDATA" && chown -R postgres:postgres "$PGDATA"
  until pg_isready -h postgres_primary -U "$POSTGRES_USER" -d "$POSTGRES_DB"; do
    echo "primary күтілуде..."; sleep 2
  done
  export PGPASSWORD="$REPLICATOR_PASSWORD"
  if command -v gosu >/dev/null 2>&1; then RUNAS="gosu postgres"; else RUNAS="su-exec postgres"; fi
  $RUNAS pg_basebackup -h postgres_primary -D "$PGDATA" -U "$REPLICATOR_USER" -Fp -Xs -P -R
  echo "primary_conninfo = 'host=postgres_primary port=5432 user=$REPLICATOR_USER password=$REPLICATOR_PASSWORD application_name=iqup_standby'" >> "$PGDATA/postgresql.auto.conf"
  chmod 700 "$PGDATA"
  echo "standby бастапқы көшірмесі дайын"
fi

exec docker-entrypoint.sh postgres -c hot_standby=on
