#!/usr/bin/env bash
set -euo pipefail
: "${INGEST_URL:?спочатку: source scripts/env.sh}"
NOW=$(date -u +%Y-%m-%dT%H:%M:%S.000000Z)

echo "1) Через публічний API: валідне за схемою, але фізично неможливе значення (вологість 250 %)."
curl -sS -X POST "$INGEST_URL" -H "x-api-key: $API_KEY" -H 'content-type: application/json' \
  -d "{\"sensor_id\":\"poison-hum\",\"sensor_type\":\"humidity\",\"value\":250,\"unit\":\"%\",\"location\":{\"lat\":50.45,\"lon\":30.52},\"measured_at\":\"$NOW\"}"
echo

echo "2) Напряму в чергу (в обхід приймача): сміття, яке не є JSON."
aws sqs send-message --queue-url "$QUEUE_URL" --message-body 'це зовсім не JSON {{{' --query MessageId --output text

echo
echo "Через ~3 × visibility timeout (до 6 хв) обидва повідомлення мають з'явитись у DLQ:"
echo "  aws sqs get-queue-attributes --queue-url \"\$DLQ_URL\" --attribute-names ApproximateNumberOfMessages"
