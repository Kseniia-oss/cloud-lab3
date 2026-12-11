import json

import pytest
from botocore.exceptions import ClientError

import common
import db as dbmod
import presign


def test_to_param_types():
    assert dbmod.to_param("a", None)["value"] == {"isNull": True}
    assert dbmod.to_param("a", True)["value"] == {"booleanValue": True}
    assert dbmod.to_param("a", 3)["value"] == {"longValue": 3}
    assert dbmod.to_param("a", 1.5)["value"] == {"doubleValue": 1.5}
    assert dbmod.to_param("a", "x")["value"] == {"stringValue": "x"}


def test_retries_while_database_resumes(monkeypatch):
    monkeypatch.setattr(dbmod.time, "sleep", lambda s: None)

    class Client:
        calls = 0

        def execute_statement(self, **kw):
            Client.calls += 1
            if Client.calls < 3:
                raise ClientError({"Error": {"Code": "DatabaseResumingException", "Message": "resuming"}}, "ExecuteStatement")
            return {"formattedRecords": json.dumps([{"a": 1}])}

    api = dbmod.DataApi(Client(), "arn", "secret", "db")
    assert api.query("SELECT 1") == [{"a": 1}] and Client.calls == 3


def test_non_retryable_error_is_raised():
    class Client:
        def execute_statement(self, **kw):
            raise ClientError({"Error": {"Code": "BadRequestException", "Message": "x"}}, "ExecuteStatement")

    with pytest.raises(ClientError):
        dbmod.DataApi(Client(), "arn", "secret", "db").execute("bad")


def ev(body, key="secret"):
    return {"headers": {"x-api-key": key}, "body": json.dumps(body)}


def test_presign_ok_and_limits(monkeypatch):
    monkeypatch.setattr(common, "get_api_key", lambda: "secret")

    class S3:
        def generate_presigned_url(self, op, Params, ExpiresIn, HttpMethod):
            assert Params["ContentLength"] == 1000 and ExpiresIn == 300
            return "https://signed"

    monkeypatch.setattr(presign, "get_s3", lambda: S3())
    r = presign.handler(ev({"sensor_id": "cam-1", "content_type": "image/jpeg", "size": 1000}), None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and body["object_key"].startswith("images/cam-1/") and body["upload_url"] == "https://signed"
    for bad in ({"sensor_id": "cam-1", "content_type": "image/jpeg", "size": 2 * 1024 * 1024},
                {"sensor_id": "cam-1", "content_type": "text/html", "size": 10},
                {"sensor_id": "", "content_type": "image/png", "size": 10}):
        assert presign.handler(ev(bad), None)["statusCode"] == 400
    assert presign.handler(ev({}, key="x"), None)["statusCode"] == 401
