"""Fake monsters service, used when ownership is tested on its own."""

import json
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

STARTERS = ["mon-001", "mon-002", "mon-003"]
KNOWN = {f"mon-{i:03d}" for i in range(1, 16)}


def monster(monster_id):
    return {
        "id": monster_id,
        "name": monster_id,
        "image_url": f"/monsters/{monster_id}/image",
        "elements": ["fire"],
        "rarity": "common",
        "starter": monster_id in STARTERS,
        "stats": {"hp": 50, "attack": 50, "defence": 50, "speed": 50},
    }


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/health":
            return self.send_json(200, {"status": "ok"})
        if url.path == "/internal/starters":
            return self.send_json(200, [monster(m) for m in STARTERS])
        if url.path == "/internal/monsters":
            ids = parse_qs(url.query).get("ids", [""])[0].split(",")
            if all(i in KNOWN for i in ids):
                return self.send_json(200, [monster(i) for i in ids])
            return self.send_json(404, {"error": "monster_not_found", "message": "Unknown monster ids"})
        return self.send_json(404, {"error": "not_found", "message": "Not found."})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 5002), Handler)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain("/certs/service.crt", "/certs/service.key")
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
