#!/bin/sh
# Drops and recreates the notes database, then loads the seed data.
# Local or ephemeral targets only: never a hosted database (docs/spec.md,
# "Data safety"). Developers run this by hand; nothing in CI calls it.
#
#   scripts/db-reset.sh                       resets the local database
#   scripts/db-reset.sh --host <host>         resets the database on <host>,
#                                             for refreshing staging from seed
set -eu

host=${PGHOST:-localhost}
if [ "${1:-}" = --host ]; then
  host=${2:?db-reset: --host needs a host}
fi

dropdb --if-exists -h "$host" notes
createdb -h "$host" notes
psql -q -h "$host" -d notes -f db/schema.sql
psql -q -h "$host" -d notes -f db/seed.sql
echo "db-reset: notes on $host reset"
