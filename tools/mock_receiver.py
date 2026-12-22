"""Standalone local mock webhook receiver for the end-to-end demo."""

import hashlib
import hmac
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 9000
MOCK_SECRETS = {
    "erp": "demo-webhook-secret-erp",
    "wms": "demo-webhook-secret-wms",
}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        partner = self.headers.get("X-Mock-Partner", "erp")
        secret = MOCK_SECRETS.get(partner, "demo-webhook-secret-erp")
        timestamp = self.headers.get("X-Integration-Timestamp", "")
        signature = self.headers.get("X-Integration-Signature", "")
        expected = "sha256=" + hmac.new(
            secret.encode(),
            timestamp.encode() + b"." + body,
            hashlib.sha256,
        ).hexdigest()
        valid = hmac.compare_digest(expected, signature)
        print(f"[{partner}] valid_signature={valid} event={self.headers.get('X-Integration-Event-Id')}")
        payload = json.loads(body.decode("utf-8")) if body else {}
        response = json.dumps(
            {"received": True, "valid_signature": valid, "event_type": payload.get("event_type")}
        ).encode()
        self.send_response(200 if valid else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


if __name__ == "__main__":
    print(f"Mock webhook receiver listening on :{PORT}")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
