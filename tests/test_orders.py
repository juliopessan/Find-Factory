import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "api"))
from orders import list_orders  # noqa: E402


class TestOrders(unittest.TestCase):
    def test_sem_filtro_devolve_todos(self):
        status, body = list_orders({})
        self.assertEqual((status, len(body["pedidos"])), (200, 4))

    def test_filtro_com_data_hora_completa(self):
        status, body = list_orders({"inicio": "2026-12-01T00:00:00", "fim": "2026-12-01T23:59:59"})
        self.assertEqual([o["id"] for o in body["pedidos"]], [2, 3])


if __name__ == "__main__":
    unittest.main()
