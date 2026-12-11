import json
import os

from common import is_authorized, json_response, log, parse_json_body
from validation import validate_measurement

_sqs = None


def get_sqs():
    global _sqs
    if _sqs is None:
        import boto3

        _sqs = boto3.client("sqs")
    return _sqs


def handler(event, context):
    if not is_authorized(event):
        return json_response(401, {"error": "unauthorized", "message": "missing or invalid x-api-key"})

    try:
        payload = parse_json_body(event)
    except ValueError as exc:
        return json_response(400, {"error": "invalid_json", "message": str(exc)})

    clean, errors = validate_measurement(payload)
    if errors:
        return json_response(400, {"error": "validation_failed", "details": errors})

    try:
        resp = get_sqs().send_message(
            QueueUrl=os.environ["QUEUE_URL"],
            MessageBody=json.dumps(clean, separators=(",", ":")),
            MessageAttributes={"sensor_type": {"DataType": "String", "StringValue": clean["sensor_type"]}},
        )
    except Exception as exc:
        log("enqueue_failed", error=repr(exc), sensor_id=clean["sensor_id"])
        return json_response(503, {"error": "queue_unavailable", "message": "try again later"})

    return json_response(202, {"message_id": resp["MessageId"], "status": "accepted"})
