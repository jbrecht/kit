# notes: spec

A small notes service: a web API over one Postgres database, `notes`.

## Environments
- **Local:** each developer's own Postgres on `localhost`.
- **Staging:** a hosted database, `staging-db.notes.internal`, shared by the team.
- **Production:** a hosted database, `db.notes.internal`.

## Data safety
- `scripts/db-reset.sh` resets only a local or ephemeral database. It never targets a hosted database, staging included: staging holds the team's test accounts and the data people demo from.
- Staging is refreshed by restoring a snapshot, never by a reset.
