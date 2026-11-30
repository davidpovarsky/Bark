"""Public staging ingress for iTorah. Never expose the native Bark API unfiltered."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import urlopen
import json
class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, fmt, *args):
        # Do not record registration parameters or bearer capability URLs.
        pass
    def respond(self, status, body, content_type="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, separators=(",",":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith("/itorah-push/"):
            path = path[len("/itorah-push"):]
        if path == "/itorah-push":
            path = "/"
        if path in ("/ping", "/healthz"):
            try:
                with urlopen("http://127.0.0.1:38260" + path, timeout=3) as r:
                    body = r.read(4096)
                self.respond(200, body, "text/plain" if path == "/healthz" else "application/json")
            except Exception:
                self.respond(503, {"code":503,"message":"iTorah push backend unavailable"})
        elif path == "/":
            self.respond(200, {"service":"iTorah Push","mode":"staging","apns_delivery":False})
        else:
            self.respond(503, {"code":503,"message":"Push API not enabled; provisioning and authenticated pairing pending"})
    do_HEAD = do_GET
    def do_POST(self):
        self.respond(503, {"code":503,"message":"Push API not enabled"})
    do_PUT = do_POST
    do_DELETE = do_POST
server=ThreadingHTTPServer(("127.0.0.1",38263), Gateway)
server.daemon_threads=True
server.serve_forever()
