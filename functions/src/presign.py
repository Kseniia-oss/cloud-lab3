import os
import re
import uuid
from datetime import datetime, timezone

from common import is_authorized, json_response, log, parse_json_body
from processing import MAX_IMAGE_BYTES
from validation import SENSOR_ID_RE

CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png"}
_s3 = None


def get_s3():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config

        _s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION"), endpoint_url=f"https://s3.{os.environ.get('AWS_REGION')}.amazonaws.com", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def handler(event, context):
    if not is_authorized(event):
        return json_response(401, {"error": "unauthorized", "message": "missing or invalid x-api-key"})
    try:
        body = parse_json_body(event)
    except ValueError as exc:
        return json_response(400, {"error": "invalid_json", "message": str(exc)})

    errors = []
    if not isinstance(body, dict):
        return json_response(400, {"error": "validation_failed", "details": ["body must be a JSON object"]})
    sensor_id, ctype, size = body.get("sensor_id"), body.get("content_type"), body.get("size")
    if not isinstance(sensor_id, str) or not SENSOR_ID_RE.match(sensor_id):
        errors.append("sensor_id: required string, 1-64 chars [A-Za-z0-9_.:-]")
    if ctype not in CONTENT_TYPES:
        errors.append(f"content_type: must be one of {sorted(CONTENT_TYPES)}")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_IMAGE_BYTES:
        errors.append(f"size: required integer in [1, {MAX_IMAGE_BYTES}] (bytes)")
    if errors:
        return json_response(400, {"error": "validation_failed", "details": errors})

    ttl = int(os.environ.get("UPLOAD_TTL", "300"))
    day = datetime.now(timezone.utc).strftime("%Y/%m/%d")
    key = f"images/{sensor_id}/{day}/{uuid.uuid4()}.{CONTENT_TYPES[ctype]}"
    url = get_s3().generate_presigned_url(
        "put_object",
        Params={"Bucket": os.environ["IMAGE_BUCKET"], "Key": key, "ContentType": ctype, "ContentLength": size},
        ExpiresIn=ttl,
        HttpMethod="PUT",
    )
    log("presigned_upload", sensor_id=sensor_id, object_key=key, size=size)
    return json_response(
        200,
        {"upload_url": url, "method": "PUT", "headers": {"Content-Type": ctype}, "object_key": key, "expires_in": ttl},
    )
