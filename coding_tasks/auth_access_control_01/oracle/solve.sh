#!/bin/sh
# Copy the reference solution onto a starter tree. Remote oracle execution is not wired up.
set -eu
SRC=$(CDPATH= cd -- "$(dirname "$0")/solution" && pwd)
DEST=${1:-/app}
mkdir -p "$DEST/routes"
cp "$SRC/app.py" "$SRC/database.py" "$SRC/schema.sql" "$SRC/seed.py" "$DEST/"
cp "$SRC/routes/"*.py "$DEST/routes/"
