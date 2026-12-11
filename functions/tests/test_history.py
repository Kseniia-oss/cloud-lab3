import json

import common
import history
from helpers import FakeDb, FakeTable, msg


def ev(sensor_id="temp-001", qs=None, key="secret"):
    return {"headers": {"x-api-key": key}, "pathParameters": {"sensor_id": sensor_id}, "queryStringParameters": qs}


def seed(db):
    for i in range(5):
        db.execute("", {"sensor_id": "temp-001", "measured_at": f"2026-12-11T10:00:0{i}.000000Z", "sensor_type": "temperature",
                        "value": 20.0 + i, "unit": "C", "normalized_value": 20.0 + i, "normalized_unit": "C", "delta": 1.0,
                        "is_anomaly": False, "anomaly_reason": None, "lat": 50.0, "lon": 30.0, "object_key": None})


def setup(monkeypatch):
    db = FakeDb()
    seed(db)
    monkeypatch.setattr(common, "get_api_key", lambda: "secret")
    monkeypatch.setattr(history, "get_db", lambda: db)
    return db


def test_reverse_chronological_with_range_and_limit(monkeypatch):
    setup(monkeypatch)
    r = history.handler(ev(qs={"from": "2026-12-11T10:00:01Z", "to": "2026-12-11T10:00:03Z", "limit": "2"}), None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and isinstance(body, list)
    assert [i["measured_at"][17:19] for i in body] == ["03", "02"]
    assert body[0]["location"] == {"lat": 50.0, "lon": 30.0}


def test_plus_decoded_as_space_is_tolerated(monkeypatch):
    setup(monkeypatch)
    r = history.handler(ev(qs={"from": "2026-12-11T10:00:03 00:00"}), None)
    assert [i["measured_at"][17:19] for i in json.loads(r["body"])] == ["04", "03"]


def test_validation_errors(monkeypatch):
    setup(monkeypatch)
    for qs in ({"limit": "0"}, {"limit": "abc"}, {"limit": "5000"}, {"from": "bad"}, {"from": "2026-12-12T00:00:00Z", "to": "2026-12-11T00:00:00Z"}, {"source": "x"}):
        assert history.handler(ev(qs=qs), None)["statusCode"] == 400, qs
    assert history.handler(ev(sensor_id="bad id!"), None)["statusCode"] == 400


def test_requires_api_key(monkeypatch):
    setup(monkeypatch)
    assert history.handler(ev(key="nope"), None)["statusCode"] == 401


def test_dynamodb_source_and_camera_urls(monkeypatch):
    setup(monkeypatch)
    captured = {}

    class T:
        def query(self, **kw):
            captured.update(kw)
            return {"Items": [{"sensor_id": "cam-1", "sensor_type": "camera", "value": 5, "unit": "bytes",
                               "location": {"lat": 1, "lon": 2}, "measured_at": "2026-12-11T10:00:00.000000Z",
                               "object_key": "images/cam-1/a.jpg"}]}

    class S3:
        def generate_presigned_url(self, op, Params, ExpiresIn):
            return f"https://signed/{Params['Key']}?exp={ExpiresIn}"

    monkeypatch.setattr(history, "get_table", lambda: T())
    monkeypatch.setattr(history, "get_s3_signer", lambda: S3())
    r = history.handler(ev(sensor_id="cam-1", qs={"source": "dynamodb", "limit": "3"}), None)
    body = json.loads(r["body"])
    assert r["headers"]["x-data-source"] == "dynamodb"
    assert captured["ScanIndexForward"] is False and captured["Limit"] == 3
    assert body[0]["image_url"].startswith("https://signed/images/cam-1/a.jpg") and "object_key" not in body[0]
