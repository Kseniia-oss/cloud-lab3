import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-central-1")
os.environ.setdefault("AWS_REGION", "eu-central-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.update(
    DB_CLUSTER_ARN="arn:aws:rds:eu-central-1:111111111111:cluster:x",
    DB_SECRET_ARN="arn:aws:secretsmanager:eu-central-1:111111111111:secret:x",
    DB_NAME="telemetry",
    RAW_TABLE="raw",
    IMAGE_BUCKET="bucket",
    QUEUE_URL="https://sqs.eu-central-1.amazonaws.com/111111111111/q",
    API_KEY_PARAM="/x/api_key",
)
