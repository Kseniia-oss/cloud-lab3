import copy
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import emulator

BASE = {
    "ingest_url": "http://x/measurements",
    "api_key": "k",
    "sensors": [{"sensor_id": "t1", "sensor_type": "temperature", "unit": "C", "interval_ms": 50, "location": {"lat": 1, "lon": 2}}],
}


def cfg(**over):
    c = copy.deepcopy(BASE)
    c.update(over)
    return c


def test_valid_config_gets_defaults():
    c = emulator.validate_config(cfg())
    assert c["duration_seconds"] == 300 and c["anomaly_probability"] == 0.005


@pytest.mark.parametrize("ms", [19, 101, 0, -5])
def test_interval_bounds_enforced(ms):
    c = cfg()
    c["sensors"][0]["interval_ms"] = ms
    with pytest.raises(emulator.ConfigError):
        emulator.validate_config(c)


def test_bounds_inclusive():
    for ms in (20, 100):
        c = cfg()
        c["sensors"][0]["interval_ms"] = ms
        emulator.validate_config(c)


@pytest.mark.parametrize("bad", [{"ingest_url": ""}, {"api_key": ""}, {"sensors": []}])
def test_missing_required(bad):
    with pytest.raises(emulator.ConfigError):
        emulator.validate_config(cfg(**bad))


def test_wrong_unit_for_type():
    c = cfg()
    c["sensors"][0]["unit"] = "%"
    with pytest.raises(emulator.ConfigError):
        emulator.validate_config(c)


def test_camera_interval_bounds():
    cam = {"enabled": True, "sensor_id": "c", "interval_seconds": 5, "location": {"lat": 1, "lon": 2}}
    with pytest.raises(emulator.ConfigError):
        emulator.validate_config(cfg(camera=cam))
    cam["interval_seconds"] = 10
    emulator.validate_config(cfg(camera=cam))


def test_value_model_stays_realistic_and_is_seedable():
    m = emulator.ValueModel("temperature", 0.0, random.Random(1))
    vals = [m.next() for _ in range(5000)]
    assert all(-10 <= v <= 45 for v in vals) and max(vals) - min(vals) < 10
    assert emulator.ValueModel("humidity", 0.0, random.Random(7)).next() == emulator.ValueModel("humidity", 0.0, random.Random(7)).next()


def test_unit_conversion():
    assert emulator.convert_unit("temperature", 100.0, "F") == 212.0
    assert emulator.convert_unit("light", 2500.0, "klx") == 2.5


def test_jpeg_under_1mb():
    assert len(emulator.make_jpeg("cam")) < 1024 * 1024
