#!/usr/bin/env bash
set -euo pipefail
: "${DB_CLUSTER_ARN:?спочатку: source scripts/env.sh}"
for attempt in 1 2 3 4 5 6; do
  if out=$(aws rds-data execute-statement --resource-arn "$DB_CLUSTER_ARN" --secret-arn "$DB_SECRET_ARN" \
        --database "$DB_NAME" --sql "$1" --format-records-as JSON --query formattedRecords --output text 2>&1); then
    echo "$out" | python3 -m json.tool 2>/dev/null || echo "$out"; exit 0
  fi
  echo "(спроба $attempt) $out" | head -c 200 >&2; echo >&2; sleep 8
done
exit 1
