"""Servidor HTTP minimo: GET /pedidos?inicio=...&fim=..."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

from orders import list_orders


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/pedidos":
            self.send_response(404); self.end_headers(); return
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        status, body = list_orders(query)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
