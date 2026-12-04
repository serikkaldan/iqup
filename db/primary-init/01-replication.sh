#!/bin/sh
# Primary: репликация рөлін жасау және pg_hba.conf-қа рұқсат қосу (Lab 10/11)
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE ${REPLICATOR_USER:-replicator} WITH REPLICATION LOGIN PASSWORD '${REPLICATOR_PASSWORD:-replpass}';
SQL

echo "host replication ${REPLICATOR_USER:-replicator} 0.0.0.0/0 scram-sha-256" >> "$PGDATA/pg_hba.conf"
