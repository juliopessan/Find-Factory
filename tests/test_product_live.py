"""Sobe o servidor real e confronta o mapa de features.

Rota publicada no servidor ou campo do formulario sem entrada no mapa falha.
A feature que o agente nao colocou no mapa nao passa calada.

Execucao local. Nao e PASS da Factory: falta URL em --ref (kind=observed ou ci).
Entradas via=browser sao abertas por tests.test_product_screen.
"""
import ast
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "docs" / "specs" / "feature-map.json"
EXPECT_KEYS = {"status", "ids", "erro", "contains"}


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


def decode(raw):
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw.decode("utf-8", "replace")


def fetch(port, path):
    url = f"http://127.0.0.1:{port}{path}"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, decode(response.read())
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
            code = exc.code
        finally:
            exc.close()
        return code, decode(raw)


def published_paths(source):
    """Caminhos que o servidor responde: chaves de PAGES e url.path == '/...'."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "PAGES" and isinstance(node.value, ast.Dict):
                    for key in node.value.keys:
                        if isinstance(key, ast.Constant) and isinstance(key.value, str):
                            found.add(key.value)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
            left = node.left
            comp = node.comparators[0]
            if (isinstance(left, ast.Attribute) and left.attr == "path"
                    and isinstance(comp, ast.Constant) and isinstance(comp.value, str) and comp.value.startswith("/")):
                found.add(comp.value)
    return found


def input_names(html):
    return set(re.findall(r"<input\b[^>]*\bname=\"([^\"]+)\"", html))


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
    if "contains" in expect:
        text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
        if expect["contains"] not in text:
            found.append(f"nao contem {expect['contains']!r}")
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

    def test_rota_publicada_esta_no_mapa(self):
        published = published_paths((ROOT / "src" / "api" / "server.py").read_text(encoding="utf-8"))
        self.assertTrue(published)
        covered = {f["path"].split("?", 1)[0] for f in self.mapa["features"] if f.get("via") == "http" and isinstance(f.get("path"), str)}
        self.assertEqual(sorted(published - covered), [])

    def test_campo_da_tela_esta_no_mapa(self):
        names = input_names((ROOT / "src" / "ui" / "index.html").read_text(encoding="utf-8"))
        self.assertTrue(names)
        covered = set()
        for feature in self.mapa["features"]:
            if feature.get("via") == "browser":
                covered.update((feature.get("fill") or {}).keys())
        self.assertEqual(sorted(names - covered), [])

    def test_browser_aponta_para_a_tela(self):
        browser = [f for f in self.mapa["features"] if f.get("via") == "browser"]
        self.assertGreaterEqual(len(browser), 1)
        for feature in browser:
            self.assertEqual(feature.get("page"), "/", feature["id"])
            self.assertEqual(set(feature.get("fill") or {}), {"inicio", "fim"}, feature["id"])
            self.assertTrue(feature.get("expect_text"), feature["id"])
            self.assertIn(feature.get("expect_in"), ("#erro", "#lista"), feature["id"])


if __name__ == "__main__":
    unittest.main()
