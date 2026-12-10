"""Sobe o servidor real e confronta o mapa de features.

Execucao local. Nao e PASS da Factory: falta URL em --ref (kind=observed ou ci).
Entradas via=browser ficam NOT_RUN.
"""
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "docs" / "specs" / "feature-map.json"
EXPECT_KEYS = {"status", "ids", "erro"}


def load_map():
    data = json.loads(MAP.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("features"), list) or not data["features"]:
        raise AssertionError("feature-map.json precisa de features")
    ids = [f.get("id") for f in data["features"]]
    if len(ids) != len(set(ids)) or any(not isinstance(i, str) or not i for i in ids):
        raise AssertionError("cada feature precisa de id unico")
    return data


def load_handler():
    api = str(ROOT / "src" / "api")
    sys.path.insert(0, api)
    try:
        import server as server_mod  # servidor real, nao a funcao pura
        return server_mod.Handler
    finally:
        sys.path.remove(api)


class Quiet(load_handler()):
    def log_message(self, fmt, *args):
        return


def fetch(port, path):
    url = f"http://127.0.0.1:{port}{path}"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
            code = exc.code
        finally:
            exc.close()
        if not raw:
            return code, {}
        try:
            return code, json.loads(raw)
        except json.JSONDecodeError:
            return code, {"raw": raw.decode("utf-8", "replace")}


def mismatches(status, body, expect):
    unknown = set(expect) - EXPECT_KEYS
    if unknown:
        return [f"expect desconhecido: {sorted(unknown)}"]
    found = []
    if status != expect["status"]:
        found.append(f"status {status} != {expect['status']}")
    if "ids" in expect:
        got = [p["id"] for p in body.get("pedidos", [])] if isinstance(body, dict) else []
        if got != expect["ids"]:
            found.append(f"ids {got} != {expect['ids']}")
    if "erro" in expect and (not isinstance(body, dict) or body.get("erro") != expect["erro"]):
        found.append(f"erro {body!r} != {expect['erro']!r}")
    return found


class TestProductLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapa = load_map()
        cls.httpd = HTTPServer(("127.0.0.1", 0), Quiet)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_joana_esta_no_mapa(self):
        ids = [f["id"] for f in self.mapa["features"]]
        self.assertIn("fim-anterior-ao-inicio", ids)

    def test_http_bate_com_o_mapa(self):
        http = [f for f in self.mapa["features"] if f.get("via") == "http"]
        self.assertGreaterEqual(len(http), 1)
        for feature in http:
            self.assertEqual(feature.get("method"), "GET", feature["id"])
            path = feature.get("path")
            self.assertIsInstance(path, str)
            self.assertTrue(path.startswith("/"), feature["id"])
            status, body = fetch(self.port, path)
            bad = mismatches(status, body, feature["expect"])
            self.assertEqual(bad, [], f"{feature['id']}: {bad}")

    def test_browser_fica_not_run(self):
        browser = [f for f in self.mapa["features"] if f.get("via") == "browser"]
        self.assertGreaterEqual(len(browser), 1)
        for feature in browser:
            self.assertTrue(feature.get("page"), feature["id"])
            self.assertTrue(feature.get("reach"), feature["id"])
            page = ROOT / feature["page"]
            self.assertTrue(page.is_file(), feature["page"])


if __name__ == "__main__":
    unittest.main()
