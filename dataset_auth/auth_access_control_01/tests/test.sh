#!/bin/sh
set -eu
python3 /tests/grade_coding.py \
  --submission /logs/artifacts/submission.tar \
  --report /logs/artifacts/requirement_report.json \
  --command-log /logs/artifacts/command_log.jsonl \
  --requirements /tests/requirements.json \
  --private-tests /tests/private_tests \
  --public-tests /tests/public_tests \
  --reward-json /logs/verifier/reward.json \
  --details-json /logs/verifier/details.json
