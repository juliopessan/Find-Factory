"""Servidor HTTP minimo: a tela em /, o script em /filters.js e GET /pedidos."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from orders import list_orders

UI = Path(__file__).resolve().parent.parent / "ui"
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/filters.js": ("filters.js", "text/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/pedidos":
            self._pedidos(url)
            return
        page = PAGES.get(url.path)
        if page is None:
            self.send_response(404)
            self.end_headers()
            return
        name, content_type = page
        data = (UI / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _pedidos(self, url):
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        status, body = list_orders(query)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
