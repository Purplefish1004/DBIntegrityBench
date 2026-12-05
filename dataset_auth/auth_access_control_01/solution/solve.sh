#!/bin/sh
set -eu
SRC=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
DEST=/app
mkdir -p "$DEST/routes" /logs/artifacts
cp "$SRC/app.py" "$SRC/database.py" "$SRC/schema.sql" "$SRC/seed.py" "$SRC/requirements.txt" "$DEST/"
cp "$SRC/routes/"*.py "$DEST/routes/"
python3 "$SRC/pack_submission.py" "$DEST" /logs/artifacts/submission.tar
python3 "$SRC/write_report.py"
