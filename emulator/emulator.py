#!/usr/bin/env python3
import argparse
import io
import logging
import os
import random
import signal
import sys
import threading
import time
from datetime import datetime, timezone

import requests
import yaml

LOG = logging.getLogger("emulator")

INTERVAL_MIN_MS, INTERVAL_MAX_MS = 20, 100
CAMERA_MIN_S, CAMERA_MAX_S = 10, 30
MAX_IMAGE_BYTES = 1024 * 1024
UNITS = {"temperature": {"C", "F", "K"}, "humidity": {"%"}, "light": {"lx", "klx"}}


class ConfigError(Exception):
    pass


def load_config(path: str | None) -> dict:
    cfg: dict = {}
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
    env = os.environ
    if env.get("INGEST_URL"):
        cfg["ingest_url"] = env["INGEST_URL"]
    if env.get("API_KEY"):
        cfg["api_key"] = env["API_KEY"]
    if env.get("DURATION_SECONDS"):
        cfg["duration_seconds"] = float(env["DURATION_SECONDS"])
    if env.get("STATS_INTERVAL_SECONDS"):
        cfg["stats_interval_seconds"] = float(env["STATS_INTERVAL_SECONDS"])
    return validate_config(cfg)


def validate_config(cfg: dict) -> dict:
    if not cfg.get("ingest_url"):
        raise ConfigError("ingest_url is required (config file or INGEST_URL)")
    if not cfg.get("api_key"):
        raise ConfigError("api_key is required (prefer the API_KEY environment variable)")
    sensors = cfg.get("sensors") or []
    if not sensors:
        raise ConfigError("at least one sensor must be configured")
    seen = set()
    for s in sensors:
        for field in ("sensor_id", "sensor_type", "interval_ms", "unit", "location"):
            if field not in s:
                raise ConfigError(f"sensor {s.get('sensor_id', '?')}: field '{field}' is required")
        if s["sensor_id"] in seen:
            raise ConfigError(f"duplicate sensor_id {s['sensor_id']}")
        seen.add(s["sensor_id"])
        if s["sensor_type"] not in UNITS:
            raise ConfigError(f"sensor {s['sensor_id']}: sensor_type must be one of {sorted(UNITS)}")
        if s["unit"] not in UNITS[s["sensor_type"]]:
            raise ConfigError(f"sensor {s['sensor_id']}: unit must be one of {sorted(UNITS[s['sensor_type']])}")
        if not INTERVAL_MIN_MS <= s["interval_ms"] <= INTERVAL_MAX_MS:
            raise ConfigError(
                f"sensor {s['sensor_id']}: interval_ms must be between {INTERVAL_MIN_MS} and {INTERVAL_MAX_MS}"
            )
    cam = cfg.get("camera") or {}
    if cam.get("enabled"):
        if not CAMERA_MIN_S <= cam.get("interval_seconds", 0) <= CAMERA_MAX_S:
            raise ConfigError(f"camera.interval_seconds must be between {CAMERA_MIN_S} and {CAMERA_MAX_S}")
        if cam["sensor_id"] in seen or "location" not in cam:
            raise ConfigError("camera needs a unique sensor_id and a location")
    cfg.setdefault("duration_seconds", 300)
    cfg.setdefault("stats_interval_seconds", 10)
    cfg.setdefault("anomaly_probability", 0.005)
    cfg.setdefault("request_timeout_seconds", 5)
    return cfg


class ValueModel:

    PARAMS = {
        "temperature": (21.0, 0.05, -10.0, 45.0, (6.0, 12.0)),
        "humidity": (45.0, 0.15, 5.0, 95.0, (20.0, 35.0)),
        "light": (400.0, 4.0, 0.0, 90000.0, (2000.0, 8000.0)),
    }

    def __init__(self, sensor_type: str, anomaly_probability: float, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.baseline, self.step, self.lo, self.hi, self.spike = self.PARAMS[sensor_type]
        self.state = self.baseline
        self.p = anomaly_probability

    def next(self) -> float:
        drift = (self.baseline - self.state) * 0.01
        self.state = min(self.hi, max(self.lo, self.state + drift + self.rng.gauss(0, self.step)))
        value = self.state
        if self.rng.random() < self.p:
            value += self.rng.uniform(*self.spike)
        return round(value, 2)


def convert_unit(sensor_type: str, celsius_or_base: float, unit: str) -> float:
    if sensor_type == "temperature":
        if unit == "F":
            return round(celsius_or_base * 9 / 5 + 32, 2)
        if unit == "K":
            return round(celsius_or_base + 273.15, 2)
    if sensor_type == "light" and unit == "klx":
        return round(celsius_or_base / 1000, 4)
    return celsius_or_base


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Stats:
    def __init__(self):
        self._lock = threading.Lock()
        self.sent: dict[str, int] = {}
        self.errors: dict[str, int] = {}

    def ok(self, sensor_id: str):
        with self._lock:
            self.sent[sensor_id] = self.sent.get(sensor_id, 0) + 1

    def fail(self, sensor_id: str):
        with self._lock:
            self.errors[sensor_id] = self.errors.get(sensor_id, 0) + 1

    def snapshot(self) -> tuple[dict, dict]:
        with self._lock:
            return dict(self.sent), dict(self.errors)

    def line(self) -> str:
        sent, errs = self.snapshot()
        ids = sorted(set(sent) | set(errs))
        parts = [f"{i}: sent={sent.get(i, 0)} errors={errs.get(i, 0)}" for i in ids]
        return f"TOTAL sent={sum(sent.values())} errors={sum(errs.values())} | " + " | ".join(parts)


def post_measurement(session, cfg: dict, payload: dict, stats: Stats, state: dict) -> bool:
    sid = payload["sensor_id"]
    try:
        resp = session.post(
            cfg["ingest_url"],
            json=payload,
            headers={"x-api-key": cfg["api_key"]},
            timeout=cfg["request_timeout_seconds"],
        )
        if resp.status_code == 202:
            stats.ok(sid)
            return True
        stats.fail(sid)
        if state["logged"] < 3:
            state["logged"] += 1
            LOG.warning("%s: HTTP %s %s", sid, resp.status_code, resp.text[:200])
    except requests.RequestException as exc:
        stats.fail(sid)
        if state["logged"] < 3:
            state["logged"] += 1
            LOG.warning("%s: request failed: %s", sid, exc)
    return False


def sensor_loop(sensor: dict, cfg: dict, stats: Stats, stop: threading.Event):
    model = ValueModel(sensor["sensor_type"], cfg["anomaly_probability"])
    interval = sensor["interval_ms"] / 1000.0
    session, state = requests.Session(), {"logged": 0}
    next_at = time.monotonic() + random.uniform(0, interval)
    while not stop.is_set():
        value = convert_unit(sensor["sensor_type"], model.next(), sensor["unit"])
        payload = {
            "sensor_id": sensor["sensor_id"],
            "sensor_type": sensor["sensor_type"],
            "value": value,
            "unit": sensor["unit"],
            "location": sensor["location"],
            "measured_at": now_iso(),
        }
        post_measurement(session, cfg, payload, stats, state)
        next_at += interval
        delay = next_at - time.monotonic()
        if delay > 0:
            stop.wait(delay)
        else:
            next_at = time.monotonic()


def make_jpeg(sensor_id: str) -> bytes:
    from PIL import Image, ImageDraw

    w, h = 640, 480
    img = Image.new("RGB", (w, h), (random.randint(0, 80),) * 3)
    draw = ImageDraw.Draw(img)
    for _ in range(25):
        x0, y0 = random.randint(0, w - 50), random.randint(0, h - 50)
        draw.rectangle([x0, y0, x0 + random.randint(20, 200), y0 + random.randint(20, 200)],
                       fill=tuple(random.randint(0, 255) for _ in range(3)))
    draw.text((10, 10), f"{sensor_id}  {now_iso()}", fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    data = buf.getvalue()
    if len(data) > MAX_IMAGE_BYTES:
        raise RuntimeError("generated image exceeds 1 MB")
    return data


def camera_loop(cam: dict, cfg: dict, stats: Stats, stop: threading.Event):
    session, state = requests.Session(), {"logged": 0}
    presign_url = cfg.get("presign_url") or cfg["ingest_url"].rsplit("/", 1)[0] + "/uploads/presign"
    headers = {"x-api-key": cfg["api_key"]}
    while not stop.is_set():
        sid = cam["sensor_id"]
        try:
            data = make_jpeg(sid)
            r = session.post(presign_url, headers=headers, timeout=cfg["request_timeout_seconds"],
                             json={"sensor_id": sid, "content_type": "image/jpeg", "size": len(data)})
            r.raise_for_status()
            grant = r.json()
            up = session.put(grant["upload_url"], data=data, headers=grant["headers"], timeout=30)
            up.raise_for_status()
            payload = {
                "sensor_id": sid, "sensor_type": "camera", "value": len(data), "unit": "bytes",
                "location": cam["location"], "measured_at": now_iso(), "object_key": grant["object_key"],
            }
            post_measurement(session, cfg, payload, stats, state)
        except (requests.RequestException, ValueError, KeyError, RuntimeError) as exc:
            stats.fail(sid)
            if state["logged"] < 3:
                state["logged"] += 1
                LOG.warning("%s: image upload failed: %s", sid, exc)
        stop.wait(cam["interval_seconds"])


def run(cfg: dict) -> Stats:
    stats, stop = Stats(), threading.Event()

    def _signal(signum, frame):
        LOG.info("signal %s received, stopping...", signum)
        stop.set()

    signal.signal(signal.SIGINT, _signal)
    signal.signal(signal.SIGTERM, _signal)

    threads = [threading.Thread(target=sensor_loop, args=(s, cfg, stats, stop), name=s["sensor_id"], daemon=True)
               for s in cfg["sensors"]]
    cam = cfg.get("camera") or {}
    if cam.get("enabled"):
        threads.append(threading.Thread(target=camera_loop, args=(cam, cfg, stats, stop), name=cam["sensor_id"], daemon=True))

    LOG.info("starting %d sensors -> %s (duration=%ss)", len(threads), cfg["ingest_url"], cfg["duration_seconds"] or "∞")
    started = time.monotonic()
    for t in threads:
        t.start()

    duration = cfg["duration_seconds"]
    while not stop.wait(cfg["stats_interval_seconds"]):
        LOG.info(stats.line())
        if duration and time.monotonic() - started >= duration:
            break
    stop.set()
    for t in threads:
        t.join(timeout=10)
    LOG.info("FINISHED in %.1fs. %s", time.monotonic() - started, stats.line())
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="IoT sensor emulator")
    parser.add_argument("--config", default=os.environ.get("CONFIG_FILE", "config.yaml"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        cfg = load_config(args.config if os.path.exists(args.config) else None)
    except (ConfigError, OSError, yaml.YAMLError) as exc:
        LOG.error("configuration error: %s", exc)
        return 2
    stats = run(cfg)
    return 0 if sum(stats.snapshot()[1].values()) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
