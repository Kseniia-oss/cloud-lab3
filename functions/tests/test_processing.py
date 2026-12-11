import pytest

from processing import ProcessingError, process_camera, process_scalar
from helpers import msg


def test_fahrenheit_and_kelvin_converted():
    assert process_scalar(msg(value=212.0, unit="F"), None).normalized_value == 100.0
    assert process_scalar(msg(value=300.0, unit="K"), None).normalized_value == 26.85


def test_klx_converted_to_lx():
    r = process_scalar(msg(sensor_type="light", unit="klx", value=2.5), None)
    assert (r.normalized_value, r.normalized_unit) == (2500.0, "lx")


def test_delta_and_spike():
    r = process_scalar(msg(value=21.5), prev=21.4)
    assert r.delta == 0.1 and not r.is_anomaly
    r = process_scalar(msg(value=30.0), prev=21.4)
    assert r.is_anomaly and "spike" in r.anomaly_reason


def test_outside_typical_but_physical_is_anomaly_not_error():
    r = process_scalar(msg(value=60.0), prev=None)
    assert r.is_anomaly and r.anomaly_reason == "outside_typical_range"


@pytest.mark.parametrize(
    "m",
    [
        msg(sensor_type="humidity", unit="%", value=250),
        msg(sensor_type="humidity", unit="%", value=-5),
        msg(value=500),
        msg(sensor_type="light", unit="lx", value=-1),
    ],
)
def test_physically_impossible_values_rejected(m):
    with pytest.raises(ProcessingError):
        process_scalar(m, None)


def test_camera():
    m = msg(sensor_type="camera", unit="bytes", value=10, object_key="images/c/a.jpg")
    assert process_camera(m, 5000).normalized_value == 5000.0
    with pytest.raises(ProcessingError):
        process_camera(m, None)
    with pytest.raises(ProcessingError):
        process_camera(m, 2 * 1024 * 1024)
