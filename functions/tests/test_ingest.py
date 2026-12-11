import json

import ingest
import common
from helpers import msg


class FakeSqs:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send_message(self, **kw):
        if self.fail:
            raise RuntimeError("boom")
        self.sent.append(kw)
        return {"MessageId": "abc-123"}


def event(body, key="secret"):
    return {"headers": {"X-Api-Key": key} if key else {}, "body": body if isinstance(body, str) else json.dumps(body)}


def setup(monkeypatch, sqs):
    monkeypatch.setattr(common, "get_api_key", lambda: "secret")
    monkeypatch.setattr(ingest, "get_sqs", lambda: sqs)


def test_accepts_valid(monkeypatch):
    sqs = FakeSqs()
    setup(monkeypatch, sqs)
    r = ingest.handler(event(msg()), None)
    assert r["statusCode"] == 202
    assert json.loads(r["body"])["message_id"] == "abc-123"
    sent = json.loads(sqs.sent[0]["MessageBody"])
    assert sent["sensor_id"] == "temp-001"


def test_rejects_wrong_or_missing_key(monkeypatch):
    sqs = FakeSqs()
    setup(monkeypatch, sqs)
    assert ingest.handler(event(msg(), key="wrong"), None)["statusCode"] == 401
    assert ingest.handler(event(msg(), key=None), None)["statusCode"] == 401
    assert sqs.sent == []


def test_400_with_details(monkeypatch):
    sqs = FakeSqs()
    setup(monkeypatch, sqs)
    r = ingest.handler(event(msg(sensor_type="x", value="a")), None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 400 and body["error"] == "validation_failed" and len(body["details"]) == 2
    assert sqs.sent == []


def test_invalid_json_and_empty(monkeypatch):
    setup(monkeypatch, FakeSqs())
    assert ingest.handler(event("{not json"), None)["statusCode"] == 400
    assert ingest.handler({"headers": {"x-api-key": "secret"}}, None)["statusCode"] == 400


def test_queue_failure_is_503(monkeypatch):
    setup(monkeypatch, FakeSqs(fail=True))
    assert ingest.handler(event(msg()), None)["statusCode"] == 503
