import json

import processor
from helpers import FakeDb, FakeTable, msg, sqs_event


def setup(monkeypatch, db=None, table=None, size=None):
    db, table = db or FakeDb(), table or FakeTable()
    monkeypatch.setattr(processor, "get_db", lambda: db)
    monkeypatch.setattr(processor, "get_table", lambda: table)
    monkeypatch.setattr(processor, "object_size", lambda key: size)
    return db, table


def test_processes_and_stores_in_both_databases(monkeypatch):
    db, table = setup(monkeypatch)
    out = processor.handler(sqs_event(msg()), None)
    assert out == {"batchItemFailures": []}
    assert len(db.rows) == 1 and len(table.items) == 1


def test_idempotent_redelivery(monkeypatch):
    db, table = setup(monkeypatch)
    ev = sqs_event(msg(), msg())
    assert processor.handler(ev, None)["batchItemFailures"] == []
    assert processor.handler(ev, None)["batchItemFailures"] == []
    assert len(db.rows) == 1 and len(table.items) == 1


def test_delta_computed_from_previous_in_time_order(monkeypatch):
    db, _ = setup(monkeypatch)
    later = msg(value=22.0, measured_at="2026-12-11T10:00:00.050000Z")
    earlier = msg(value=21.0, measured_at="2026-12-11T10:00:00.000000Z")
    processor.handler(sqs_event(later, earlier), None)
    assert db.rows[("temp-001", later["measured_at"])]["delta"] == 1.0
    assert db.rows[("temp-001", earlier["measured_at"])]["delta"] is None


def test_poison_messages_fail_individually_rest_processed(monkeypatch):
    db, _ = setup(monkeypatch)
    good = msg()
    bad_value = msg(sensor_type="humidity", unit="%", value=250, measured_at="2026-12-11T10:00:01.000000Z")
    ev = sqs_event("this is not json", bad_value, good)
    out = processor.handler(ev, None)
    assert sorted(f["itemIdentifier"] for f in out["batchItemFailures"]) == ["m0", "m1"]
    assert len(db.rows) == 1


def test_infrastructure_error_marks_only_that_message(monkeypatch):
    db, table = setup(monkeypatch)

    class BrokenTable(FakeTable):
        def put_item(self, Item):
            raise RuntimeError("throttled")

    monkeypatch.setattr(processor, "get_table", lambda: BrokenTable())
    out = processor.handler(sqs_event(msg()), None)
    assert out["batchItemFailures"] == [{"itemIdentifier": "m0"}]


def test_camera_missing_object_goes_to_failures(monkeypatch):
    setup(monkeypatch, size=None)
    cam = msg(sensor_id="cam-1", sensor_type="camera", unit="bytes", value=10, object_key="images/cam-1/a.jpg")
    assert processor.handler(sqs_event(cam), None)["batchItemFailures"] == [{"itemIdentifier": "m0"}]


def test_camera_ok(monkeypatch):
    db, table = setup(monkeypatch, size=5000)
    cam = msg(sensor_id="cam-1", sensor_type="camera", unit="bytes", value=10, object_key="images/cam-1/a.jpg")
    assert processor.handler(sqs_event(cam), None)["batchItemFailures"] == []
    assert next(iter(db.rows.values()))["normalized_value"] == 5000.0
