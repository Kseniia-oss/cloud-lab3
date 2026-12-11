import json
import os
from decimal import Decimal

from common import log
from db import DataApi
from processing import ProcessingError, process_camera, process_scalar
from validation import validate_measurement

_db = None
_table = None
_s3 = None

PREV_SQL = (
    "SELECT normalized_value FROM measurements "
    "WHERE sensor_id = :sensor_id AND measured_at < CAST(:measured_at AS timestamptz) "
    "ORDER BY measured_at DESC LIMIT 1"
)

INSERT_SQL = """
INSERT INTO measurements (sensor_id, measured_at, sensor_type, value, unit, normalized_value,
                          normalized_unit, delta, is_anomaly, anomaly_reason, lat, lon, object_key)
VALUES (:sensor_id, CAST(:measured_at AS timestamptz), :sensor_type, :value, :unit, :normalized_value,
        :normalized_unit, :delta, :is_anomaly, :anomaly_reason, :lat, :lon, :object_key)
ON CONFLICT (sensor_id, measured_at) DO NOTHING
"""


def get_db() -> DataApi:
    global _db
    if _db is None:
        _db = DataApi(max_wait_s=40.0)
    return _db


def get_table():
    global _table
    if _table is None:
        import boto3

        _table = boto3.resource("dynamodb").Table(os.environ["RAW_TABLE"])
    return _table


def get_s3():
    global _s3
    if _s3 is None:
        import boto3

        _s3 = boto3.client("s3")
    return _s3


def object_size(key: str) -> int | None:
    from botocore.exceptions import ClientError

    try:
        return get_s3().head_object(Bucket=os.environ["IMAGE_BUCKET"], Key=key)["ContentLength"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound", "403"):
            return None
        raise


def handle_message(msg: dict) -> dict:
    db = get_db()
    if msg["sensor_type"] == "camera":
        result = process_camera(msg, object_size(msg["object_key"]))
    else:
        rows = db.query(PREV_SQL, {"sensor_id": msg["sensor_id"], "measured_at": msg["measured_at"]})
        prev = rows[0]["normalized_value"] if rows else None
        result = process_scalar(msg, prev)

    inserted = db.execute(
        INSERT_SQL,
        {
            "sensor_id": msg["sensor_id"],
            "measured_at": msg["measured_at"],
            "sensor_type": msg["sensor_type"],
            "value": float(msg["value"]),
            "unit": msg["unit"],
            "normalized_value": result.normalized_value,
            "normalized_unit": result.normalized_unit,
            "delta": result.delta,
            "is_anomaly": result.is_anomaly,
            "anomaly_reason": result.anomaly_reason,
            "lat": float(msg["location"]["lat"]),
            "lon": float(msg["location"]["lon"]),
            "object_key": msg.get("object_key"),
        },
    )

    raw = json.loads(json.dumps(msg), parse_float=Decimal)
    get_table().put_item(Item=raw)

    return {"inserted": bool(inserted), "anomaly": result.is_anomaly, "reason": result.anomaly_reason}


def handler(event, context):
    failures, work = [], []

    for record in event["Records"]:
        try:
            msg, errors = validate_measurement(json.loads(record["body"]))
            if errors:
                raise ProcessingError("; ".join(errors))
            work.append((record["messageId"], msg))
        except (json.JSONDecodeError, ProcessingError, TypeError) as exc:
            log("message_rejected", message_id=record["messageId"], error=str(exc))
            failures.append({"itemIdentifier": record["messageId"]})

    work.sort(key=lambda item: item[1]["measured_at"])

    ok = dup = anomalies = 0
    for message_id, msg in work:
        try:
            out = handle_message(msg)
            ok += 1
            dup += 0 if out["inserted"] else 1
            anomalies += 1 if out["anomaly"] else 0
            log(
                "processed",
                sensor_id=msg["sensor_id"],
                sensor_type=msg["sensor_type"],
                measured_at=msg["measured_at"],
                duplicate=not out["inserted"],
                anomaly=out["anomaly"],
                reason=out["reason"],
            )
        except Exception as exc:
            log("message_failed", message_id=message_id, sensor_id=msg["sensor_id"], error=str(exc))
            failures.append({"itemIdentifier": message_id})

    log("batch_done", received=len(event["Records"]), ok=ok, duplicates=dup, anomalies=anomalies, failed=len(failures))
    return {"batchItemFailures": failures}
