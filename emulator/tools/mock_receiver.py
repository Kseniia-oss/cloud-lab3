#!/usr/bin/env python3
import argparse
import json
import os
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "functions", "src"))
from validation import validate_measurement

STATE = {"accepted": 0, "rejected": 0, "images": 0, "key": "test-key", "port": 8080, "by_sensor": {}}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        return self.rfile.read(int(self.headers.get("content-length", 0)))

    def do_POST(self):
        raw = self._body()
        if self.headers.get("x-api-key") != STATE["key"]:
            return self._send(401, {"error": "unauthorized"})
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid_json"})
        if self.path == "/measurements":
            clean, errors = validate_measurement(payload)
            if errors:
                STATE["rejected"] += 1
                return self._send(400, {"error": "validation_failed", "details": errors})
            STATE["accepted"] += 1
            sid = clean["sensor_id"]
            STATE["by_sensor"][sid] = STATE["by_sensor"].get(sid, 0) + 1
            return self._send(202, {"message_id": str(uuid.uuid4()), "status": "accepted"})
        if self.path == "/uploads/presign":
            key = f"images/{payload['sensor_id']}/mock/{uuid.uuid4()}.jpg"
            return self._send(200, {"upload_url": f"http://127.0.0.1:{STATE['port']}/upload/{key}", "method": "PUT",
                                    "headers": {"Content-Type": "image/jpeg"}, "object_key": key, "expires_in": 300})
        self._send(404, {"error": "not_found"})

    def do_PUT(self):
        self._body()
        STATE["images"] += 1
        self._send(200, {})

    def do_GET(self):
        self._send(200, {k: v for k, v in STATE.items() if k != "key"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--key", default="test-key")
    a = p.parse_args()
    STATE.update(key=a.key, port=a.port)
    print(f"mock receiver on http://127.0.0.1:{a.port}  (GET / — статистика)")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
