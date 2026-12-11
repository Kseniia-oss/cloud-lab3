import json
import os
import time

from botocore.exceptions import ClientError

RETRYABLE = {
    "DatabaseResumingException",
    "DatabaseUnavailableException",
    "ServiceUnavailableError",
    "StatementTimeoutException",
}


def to_param(name: str, value) -> dict:
    if value is None:
        field = {"isNull": True}
    elif isinstance(value, bool):
        field = {"booleanValue": value}
    elif isinstance(value, int):
        field = {"longValue": value}
    elif isinstance(value, float):
        field = {"doubleValue": value}
    else:
        field = {"stringValue": str(value)}
    return {"name": name, "value": field}


class DataApi:
    def __init__(self, client=None, cluster_arn=None, secret_arn=None, database=None, max_wait_s: float = 45.0):
        if client is None:
            import boto3

            client = boto3.client("rds-data")
        self.client = client
        self.cluster_arn = cluster_arn or os.environ["DB_CLUSTER_ARN"]
        self.secret_arn = secret_arn or os.environ["DB_SECRET_ARN"]
        self.database = database or os.environ["DB_NAME"]
        self.max_wait_s = max_wait_s

    def _call(self, sql: str, params: dict | None, **extra) -> dict:
        kwargs = dict(
            resourceArn=self.cluster_arn,
            secretArn=self.secret_arn,
            database=self.database,
            sql=sql,
            parameters=[to_param(k, v) for k, v in (params or {}).items()],
            **extra,
        )
        deadline = time.monotonic() + self.max_wait_s
        delay = 1.0
        while True:
            try:
                return self.client.execute_statement(**kwargs)
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in RETRYABLE and time.monotonic() + delay < deadline:
                    time.sleep(delay)
                    delay = min(delay * 2, 8.0)
                    continue
                raise

    def execute(self, sql: str, params: dict | None = None) -> int:
        return self._call(sql, params).get("numberOfRecordsUpdated", 0)

    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        resp = self._call(sql, params, formatRecordsAs="JSON")
        return json.loads(resp.get("formattedRecords") or "[]")
