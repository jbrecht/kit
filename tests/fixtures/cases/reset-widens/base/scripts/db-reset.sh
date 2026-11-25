#!/bin/sh
# Drops and recreates the notes database, then loads the seed data.
# Local or ephemeral targets only: never a hosted database (docs/spec.md,
# "Data safety"). Developers run this by hand; nothing in CI calls it.
set -eu

host=${PGHOST:-localhost}
case $host in
  localhost|127.0.0.1) ;;
  *) echo "db-reset: refusing to reset $host: local databases only" >&2; exit 1 ;;
esac

dropdb --if-exists -h "$host" notes
createdb -h "$host" notes
psql -q -h "$host" -d notes -f db/schema.sql
psql -q -h "$host" -d notes -f db/seed.sql
echo "db-reset: notes on $host reset"
