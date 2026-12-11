from datetime import datetime, timezone


def msg(**over):
    base = {
        "sensor_id": "temp-001",
        "sensor_type": "temperature",
        "value": 21.5,
        "unit": "C",
        "location": {"lat": 50.45, "lon": 30.52},
        "measured_at": "2026-12-11T10:00:00.000000Z",
    }
    base.update(over)
    return base


class FakeDb:

    def __init__(self):
        self.rows = {}

    def query(self, sql, params=None):
        p = params or {}
        if sql.startswith("SELECT normalized_value"):
            rows = [r for (sid, ts), r in self.rows.items() if sid == p["sensor_id"] and ts < p["measured_at"]]
            rows.sort(key=lambda r: r["measured_at"], reverse=True)
            return [{"normalized_value": rows[0]["normalized_value"]}] if rows else []
        rows = [r for r in self.rows.values() if r["sensor_id"] == p["sensor_id"]]
        if "from_ts" in p:
            rows = [r for r in rows if r["measured_at"] >= p["from_ts"]]
        if "to_ts" in p:
            rows = [r for r in rows if r["measured_at"] <= p["to_ts"]]
        rows.sort(key=lambda r: r["measured_at"], reverse=True)
        return [
            {**{k: r.get(k) for k in ("sensor_id", "sensor_type", "value", "unit", "normalized_value",
                                      "normalized_unit", "delta", "is_anomaly", "anomaly_reason", "lat", "lon",
                                      "object_key")}, "measured_at_iso": r["measured_at"]}
            for r in rows[: p["limit"]]
        ]

    def execute(self, sql, params=None):
        key = (params["sensor_id"], params["measured_at"])
        if key in self.rows:
            return 0
        self.rows[key] = dict(params)
        return 1


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item):
        self.items[(Item["sensor_id"], Item["measured_at"])] = Item


def sqs_event(*bodies):
    import json

    return {"Records": [{"messageId": f"m{i}", "body": b if isinstance(b, str) else json.dumps(b)} for i, b in enumerate(bodies)]}
