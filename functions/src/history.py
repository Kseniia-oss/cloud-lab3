import os

from common import is_authorized, json_response, log
from db import DataApi
from validation import SENSOR_ID_RE, format_ts, parse_iso_utc

DEFAULT_LIMIT, MAX_LIMIT = 100, 1000

_db = None
_table = None
_s3 = None


def get_db() -> DataApi:
    global _db
    if _db is None:
        _db = DataApi(max_wait_s=25.0)
    return _db


def get_table():
    global _table
    if _table is None:
        import boto3

        _table = boto3.resource("dynamodb").Table(os.environ["RAW_TABLE"])
    return _table


def get_s3_signer():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config

        _s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION"), endpoint_url=f"https://s3.{os.environ.get('AWS_REGION')}.amazonaws.com", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def parse_params(event) -> tuple[dict | None, str | None]:
    qs = event.get("queryStringParameters") or {}
    sensor_id = (event.get("pathParameters") or {}).get("sensor_id", "")
    if not SENSOR_ID_RE.match(sensor_id):
        return None, "invalid sensor_id"

    params = {"sensor_id": sensor_id, "from": None, "to": None}
    for name in ("from", "to"):
        if qs.get(name):
            try:
                params[name] = format_ts(parse_iso_utc(qs[name]))
            except (ValueError, TypeError) as exc:
                return None, f"{name}: {exc}"
    if params["from"] and params["to"] and params["from"] > params["to"]:
        return None, "from must not be later than to"

    try:
        limit = int(qs.get("limit", DEFAULT_LIMIT))
    except ValueError:
        return None, "limit must be an integer"
    if not 1 <= limit <= MAX_LIMIT:
        return None, f"limit must be between 1 and {MAX_LIMIT}"
    params["limit"] = limit

    params["source"] = qs.get("source", "sql")
    if params["source"] not in ("sql", "dynamodb"):
        return None, "source must be 'sql' or 'dynamodb'"
    return params, None


def read_sql(p: dict) -> list[dict]:
    where, args = ["sensor_id = :sensor_id"], {"sensor_id": p["sensor_id"], "limit": p["limit"]}
    if p["from"]:
        where.append("measured_at >= CAST(:from_ts AS timestamptz)")
        args["from_ts"] = p["from"]
    if p["to"]:
        where.append("measured_at <= CAST(:to_ts AS timestamptz)")
        args["to_ts"] = p["to"]
    sql = (
        "SELECT sensor_id, sensor_type, value, unit, normalized_value, normalized_unit, delta, is_anomaly, "
        "anomaly_reason, lat, lon, object_key, "
        "to_char(measured_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') AS measured_at_iso "
        f"FROM measurements WHERE {' AND '.join(where)} ORDER BY measured_at DESC LIMIT :limit"
    )
    items = []
    for r in get_db().query(sql, args):
        items.append(
            {
                "sensor_id": r["sensor_id"],
                "sensor_type": r["sensor_type"],
                "value": r["value"],
                "unit": r["unit"],
                "normalized_value": r["normalized_value"],
                "normalized_unit": r["normalized_unit"],
                "delta": r["delta"],
                "is_anomaly": r["is_anomaly"],
                "anomaly_reason": r["anomaly_reason"],
                "location": {"lat": r["lat"], "lon": r["lon"]},
                "measured_at": r["measured_at_iso"],
                "object_key": r["object_key"],
            }
        )
    return items


def read_dynamodb(p: dict) -> list[dict]:
    from boto3.dynamodb.conditions import Key

    cond = Key("sensor_id").eq(p["sensor_id"])
    if p["from"] and p["to"]:
        cond &= Key("measured_at").between(p["from"], p["to"])
    elif p["from"]:
        cond &= Key("measured_at").gte(p["from"])
    elif p["to"]:
        cond &= Key("measured_at").lte(p["to"])
    resp = get_table().query(KeyConditionExpression=cond, ScanIndexForward=False, Limit=p["limit"])
    return [
        {
            "sensor_id": i["sensor_id"],
            "sensor_type": i["sensor_type"],
            "value": i["value"],
            "unit": i["unit"],
            "location": i["location"],
            "measured_at": i["measured_at"],
            "object_key": i.get("object_key"),
        }
        for i in resp.get("Items", [])
    ]


def attach_image_urls(items: list[dict]) -> None:
    ttl = int(os.environ.get("URL_TTL", "900"))
    for item in items:
        key = item.pop("object_key", None)
        if item["sensor_type"] == "camera" and key:
            item["image_url"] = get_s3_signer().generate_presigned_url(
                "get_object", Params={"Bucket": os.environ["IMAGE_BUCKET"], "Key": key}, ExpiresIn=ttl
            )
            item["image_url_expires_in"] = ttl


def handler(event, context):
    if not is_authorized(event):
        return json_response(401, {"error": "unauthorized", "message": "missing or invalid x-api-key"})
    params, error = parse_params(event)
    if error:
        return json_response(400, {"error": "validation_failed", "details": [error]})
    try:
        items = read_sql(params) if params["source"] == "sql" else read_dynamodb(params)
    except Exception as exc:
        log("history_failed", error=repr(exc), sensor_id=params["sensor_id"])
        return json_response(503, {"error": "storage_unavailable", "message": "try again later"})
    attach_image_urls(items)
    return json_response(200, items, {"x-data-source": params["source"]})
