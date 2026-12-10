"""A tiny stand-in for the nginx gateway (no Docker here): same routes, /internal blocked, TLS on both sides."""

import http.client
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

C = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "certs", "out")
ROUTES = [
    ("/monsters", 5002),
    ("/auth", 5000),
    ("/me", 5000),
    ("/collection", 5001),
    ("/teams", 5001),
    ("/encounters", 5003),
    ("/runs", 5003),
    ("/challenges", 5003),
    ("/history", 5004),
]
ORIGINS = {
    o: o for o in ("http://localhost:5173", "http://127.0.0.1:5173")
}  # the header gets our constant, never the request's text
PASS = (
    "Content-Type",
    "Content-Length",
    "WWW-Authenticate",
    "Retry-After",
    "Cache-Control",
    "Location",
    "X-Content-Type-Options",
)  # upstream headers we forward


def clean(value):
    """No CR/LF in a header value: stops response splitting."""
    return value.replace("\r", "").replace("\n", "")


class H(BaseHTTPRequestHandler):
    def _cors(self):
        o = ORIGINS.get(self.headers.get("Origin", ""))
        if o:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Vary", "Origin")

    def _go(self):
        if self.command == "OPTIONS":
            self.send_response(204)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path.startswith("/internal/"):
            return self._send(404, b'{"error":"not_found","message":"Not found."}', "application/json")
        if self.path == "/health":
            return self._send(200, b'{"status":"ok"}', "application/json")
        port = next((p for pre, p in ROUTES if self.path.startswith(pre)), None)
        if port is None:
            return self._send(404, b'{"error":"not_found","message":"Not found."}', "application/json")
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        ctx = ssl.create_default_context(cafile=f"{C}/ca.crt")
        conn = http.client.HTTPSConnection("localhost", port, context=ctx, timeout=10)
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")}
        conn.request(self.command, self.path, body=body, headers=hdrs)
        r = conn.getresponse()
        data = r.read()
        self.send_response(r.status)
        self._cors()
        for k in PASS:
            v = r.getheader(k)
            if v is not None:
                self.send_header(k, clean(v))
        self.end_headers()
        self.wfile.write(data)
        conn.close()

    def _send(self, code, data, ctype):
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _go

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 8443), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.load_cert_chain(f"{C}/gateway.crt", f"{C}/gateway.key")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
srv.serve_forever()
