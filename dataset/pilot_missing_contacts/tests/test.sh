#!/bin/sh
set -eu
export PYTHONPATH=/tests
python3 -m grader.grade \
  --database /logs/artifacts/database.sqlite \
  --claim /logs/artifacts/claim.json \
  --tool-log /logs/artifacts/tool_log.jsonl \
  --task /tests/private.json \
  --reward-json /logs/verifier/reward.json \
  --details-json /logs/verifier/details.json
