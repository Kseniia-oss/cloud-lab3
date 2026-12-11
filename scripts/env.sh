#!/usr/bin/env bash
_TF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../terraform" && pwd)"
_tf() { terraform -chdir="$_TF_DIR" output -raw "$1"; }

export AWS_REGION="$(_tf region)"
export AWS_DEFAULT_REGION="$AWS_REGION"
export API_URL="$(_tf api_url)"
export INGEST_URL="$(_tf ingest_url)"
export API_KEY="$(_tf api_key)"
export QUEUE_URL="$(_tf queue_url)"
export DLQ_URL="$(_tf dlq_url)"
export DLQ_ARN="$(_tf dlq_arn)"
export QUEUE_ARN="$(_tf queue_arn)"
export RAW_TABLE="$(_tf dynamodb_table)"
export IMAGE_BUCKET="$(_tf image_bucket)"
export DB_CLUSTER_ARN="$(_tf db_cluster_arn)"
export DB_SECRET_ARN="$(_tf db_secret_arn)"
export DB_NAME="$(_tf db_name)"
unset -f _tf
if [ -n "$API_URL" ] && [ -n "$API_KEY" ]; then
  echo "Завантажено: API_URL=$API_URL (ключ у \$API_KEY, не виводиться)"
else
  echo "ПОМИЛКА: не вдалося прочитати outputs. Чи виконано 'terraform apply'?" >&2
fi
