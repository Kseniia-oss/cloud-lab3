import pytest

from helpers import msg
from validation import validate_measurement


def test_valid_message_is_normalized():
    clean, errors = validate_measurement(msg(measured_at="2026-12-11T12:00:00+00:00"))
    assert errors == []
    assert clean["measured_at"] == "2026-12-11T12:00:00.000000Z"


@pytest.mark.parametrize(
    "over, fragment",
    [
        ({"sensor_id": ""}, "sensor_id"),
        ({"sensor_type": "pressure"}, "sensor_type"),
        ({"value": "21"}, "value"),
        ({"value": True}, "value"),
        ({"value": float("nan")}, "value"),
        ({"unit": "%"}, "unit"),
        ({"location": {"lat": 100, "lon": 0}}, "location.lat"),
        ({"location": "x"}, "location"),
        ({"measured_at": "2026-12-11T10:00:00"}, "measured_at"),
        ({"measured_at": "2026-12-11T10:00:00+02:00"}, "UTC"),
        ({"measured_at": "yesterday"}, "measured_at"),
        ({"object_key": "images/x/y.jpg"}, "object_key"),
    ],
)
def test_invalid_fields(over, fragment):
    clean, errors = validate_measurement(msg(**over))
    assert clean is None
    assert any(fragment in e for e in errors), errors


def test_missing_fields_reported_all_at_once():
    clean, errors = validate_measurement({})
    assert clean is None and len(errors) >= 5


def test_not_an_object():
    assert validate_measurement([1, 2])[0] is None


def test_camera_requires_object_key():
    base = msg(sensor_id="cam-1", sensor_type="camera", unit="bytes", value=1000)
    assert validate_measurement(base)[0] is None
    ok, errors = validate_measurement({**base, "object_key": "images/cam-1/2026/12/11/a.jpg"})
    assert errors == [] and ok["object_key"].startswith("images/")
    assert validate_measurement({**base, "object_key": "images/cam-1/../../etc"})[0] is None
