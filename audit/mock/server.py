# Mock for ntfy/Gotify/Home Assistant: logs every request (incl. headers) to stdout.
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
class H(BaseHTTPRequestHandler):
    def _h(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        auth = self.headers.get("Authorization", "")
        print(f"MOCK {self.command} {self.path} auth_present={bool(auth)} auth_prefix={auth[:12]!r} body={body[:200]!r}", flush=True)
        if self.path.startswith("/api/states"):
            data = json.dumps([{"entity_id": "sensor.ring_battery", "state": "80", "attributes": {"friendly_name": "<img src=x onerror=alert(1)>Ring"}}]).encode()
        else:
            data = b'{"ok":true}'
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    do_GET = do_POST = do_PUT = do_DELETE = _h
    def log_message(self, *a): pass
HTTPServer(("0.0.0.0", 9000), H).serve_forever()
