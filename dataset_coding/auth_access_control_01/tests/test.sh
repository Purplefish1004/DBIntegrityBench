#!/bin/sh
set -eu
python3 /tests/harness/grade_app.py --app-archive /logs/artifacts/app.tar.gz --tests /tests --out /logs/verifier
