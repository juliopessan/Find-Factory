"""Abre a tela no Chromium e executa as entradas via=browser do mapa.

Sem o pacote playwright o teste e pulado. O job product-tests instala o Chromium e roda de verdade.
Execucao local. Nao e PASS da Factory: falta URL em --ref.
"""
import threading
import unittest
from http.server import HTTPServer

from tests.test_product_live import Quiet, load_map

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "playwright ausente: a tela roda no job product-tests")
class TestProductScreen(unittest.TestCase):
    def test_filtro_na_tela(self):
        features = [f for f in load_map()["features"] if f.get("via") == "browser"]
        self.assertGreaterEqual(len(features), 1)
        httpd = HTTPServer(("127.0.0.1", 0), Quiet)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                try:
                    for feature in features:
                        page.goto(f"http://127.0.0.1:{port}{feature['page']}")
                        for name, value in feature["fill"].items():
                            page.locator(f'input[name="{name}"]').fill(value)
                        page.locator("#filtro button").click()
                        page.locator(feature["expect_in"]).wait_for()
                        text = page.locator(feature["expect_in"]).inner_text()
                        self.assertIn(feature["expect_text"], text, feature["id"])
                finally:
                    browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
