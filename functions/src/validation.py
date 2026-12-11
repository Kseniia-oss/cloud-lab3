import math
import re
from datetime import datetime, timezone

SENSOR_TYPES: dict[str, set[str]] = {
    "temperature": {"C", "F", "K"},
    "humidity": {"%"},
    "light": {"lx", "klx"},
    "camera": {"bytes"},
}

SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
OBJECT_KEY_RE = re.compile(r"^images/[A-Za-z0-9_.:-]{1,64}/[A-Za-z0-9_./-]{1,400}$")
TS_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def parse_iso_utc(text: str) -> datetime:
    if not isinstance(text, str):
        raise ValueError("must be a string")
    s = text.strip()
    if " " in s and "T" in s:
        s = s.replace(" ", "+")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError("timezone is required (use 'Z' or '+00:00')")
    return dt.astimezone(timezone.utc)


def format_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime(TS_FORMAT)


def validate_measurement(payload) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return None, ["body must be a JSON object"]

    sensor_id = payload.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID_RE.match(sensor_id):
        errors.append("sensor_id: required string, 1-64 chars [A-Za-z0-9_.:-]")

    sensor_type = payload.get("sensor_type")
    if sensor_type not in SENSOR_TYPES:
        errors.append(f"sensor_type: must be one of {sorted(SENSOR_TYPES)}")
        sensor_type = None

    value = payload.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        errors.append("value: required finite number")

    unit = payload.get("unit")
    if not isinstance(unit, str) or not unit:
        errors.append("unit: required non-empty string")
    elif sensor_type and unit not in SENSOR_TYPES[sensor_type]:
        errors.append(f"unit: for {sensor_type} must be one of {sorted(SENSOR_TYPES[sensor_type])}")

    lat = lon = None
    location = payload.get("location")
    if not isinstance(location, dict):
        errors.append("location: required object {lat, lon}")
    else:
        lat, lon = location.get("lat"), location.get("lon")
        for name, v, lim in (("lat", lat, 90), ("lon", lon, 180)):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > lim:
                errors.append(f"location.{name}: required number in [-{lim}, {lim}]")

    measured_at = None
    raw_ts = payload.get("measured_at")
    if raw_ts is None:
        errors.append("measured_at: required ISO 8601 timestamp in UTC")
    else:
        try:
            dt = parse_iso_utc(raw_ts)
            if dt.utcoffset() is None or (isinstance(raw_ts, str) and not re.search(r"(Z|[+-]00:?00)$", raw_ts.strip())):
                raise ValueError("must be in UTC (suffix 'Z' or '+00:00')")
            measured_at = format_ts(dt)
        except (ValueError, TypeError) as exc:
            errors.append(f"measured_at: {exc}")

    object_key = payload.get("object_key")
    if sensor_type == "camera":
        if not isinstance(object_key, str) or not OBJECT_KEY_RE.match(object_key) or ".." in object_key:
            errors.append("object_key: required for camera, format images/<sensor_id>/<path>")
    elif object_key is not None:
        errors.append("object_key: allowed only for camera sensors")

    if errors:
        return None, errors

    clean = {
        "sensor_id": sensor_id,
        "sensor_type": sensor_type,
        "value": value,
        "unit": unit,
        "location": {"lat": lat, "lon": lon},
        "measured_at": measured_at,
    }
    if object_key:
        clean["object_key"] = object_key
    return clean, []
