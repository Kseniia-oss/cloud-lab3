#!/usr/bin/env bash
set -euo pipefail
: "${API_URL:?спочатку: source scripts/env.sh}"
SENSOR="${1:?вкажіть sensor_id, напр. temp-001}"; LIMIT="${2:-5}"; SOURCE="${3:-sql}"
curl -sS -H "x-api-key: $API_KEY" "$API_URL/sensors/$SENSOR/history?limit=$LIMIT&source=$SOURCE" | python3 -m json.tool
