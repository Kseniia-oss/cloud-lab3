import hmac
import json
import logging
import os
from decimal import Decimal

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

_api_key_cache = None


def log(event: str, **fields) -> None:
    logger.info(json.dumps({"event": event, **fields}, default=str, ensure_ascii=False))


def _ssm_client():
    import boto3

    return boto3.client("ssm")


def get_api_key() -> str:
    global _api_key_cache
    if _api_key_cache is None:
        resp = _ssm_client().get_parameter(Name=os.environ["API_KEY_PARAM"], WithDecryption=True)
        _api_key_cache = resp["Parameter"]["Value"]
    return _api_key_cache


def is_authorized(event: dict) -> bool:
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    provided = headers.get("x-api-key", "")
    if not provided:
        return False
    return hmac.compare_digest(provided.encode(), get_api_key().encode())


class _Encoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        return super().default(o)


def json_response(status: int, body, headers: dict | None = None) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", **(headers or {})},
        "body": json.dumps(body, cls=_Encoder, ensure_ascii=False),
    }


def parse_json_body(event: dict):
    raw = event.get("body")
    if raw is None or raw == "":
        raise ValueError("request body is empty")
    if event.get("isBase64Encoded"):
        import base64

        raw = base64.b64decode(raw).decode("utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"body is not valid JSON: {exc.msg}") from exc
