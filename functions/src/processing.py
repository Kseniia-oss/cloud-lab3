from dataclasses import dataclass

MAX_IMAGE_BYTES = 1024 * 1024


class ProcessingError(Exception):
    pass


@dataclass
class Result:
    normalized_value: float
    normalized_unit: str
    delta: float | None
    is_anomaly: bool
    anomaly_reason: str | None


RULES = {
    "temperature": {"unit": "C", "hard": (-50.0, 100.0), "typical": (-20.0, 40.0), "max_step": 3.0},
    "humidity": {"unit": "%", "hard": (0.0, 100.0), "typical": (10.0, 90.0), "max_step": 10.0},
    "light": {"unit": "lx", "hard": (0.0, 200000.0), "typical": (0.0, 100000.0), "max_step": 1000.0},
}


def to_canonical(sensor_type: str, value: float, unit: str) -> float:
    if sensor_type == "temperature":
        if unit == "C":
            return value
        if unit == "F":
            return (value - 32.0) * 5.0 / 9.0
        if unit == "K":
            return value - 273.15
    elif sensor_type == "humidity" and unit == "%":
        return value
    elif sensor_type == "light":
        if unit == "lx":
            return value
        if unit == "klx":
            return value * 1000.0
    raise ProcessingError(f"unsupported unit {unit!r} for {sensor_type}")


def process_scalar(msg: dict, prev: float | None) -> Result:
    rule = RULES[msg["sensor_type"]]
    norm = round(to_canonical(msg["sensor_type"], float(msg["value"]), msg["unit"]), 4)

    lo, hi = rule["hard"]
    if not lo <= norm <= hi:
        raise ProcessingError(
            f"{msg['sensor_type']} value {norm} {rule['unit']} is outside the sensor range [{lo}, {hi}]"
        )

    reasons = []
    tlo, thi = rule["typical"]
    if not tlo <= norm <= thi:
        reasons.append("outside_typical_range")

    delta = None
    if prev is not None:
        delta = round(norm - prev, 4)
        if abs(delta) > rule["max_step"]:
            reasons.append("spike")

    return Result(norm, rule["unit"], delta, bool(reasons), ",".join(reasons) or None)


def process_camera(msg: dict, object_size: int | None) -> Result:
    if object_size is None:
        raise ProcessingError(f"image object {msg['object_key']!r} not found in storage")
    if object_size > MAX_IMAGE_BYTES:
        raise ProcessingError(f"image is too large: {object_size} bytes (max {MAX_IMAGE_BYTES})")
    return Result(float(object_size), "bytes", None, False, None)
