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

    def test_data_so_com_dia_inicio_e_fim(self):
        status, body = list_orders({"inicio": "2026-12-01", "fim": "2026-12-01"})
        self.assertEqual(status, 200)
        self.assertEqual([o["id"] for o in body["pedidos"]], [2, 3])

    def test_data_hora_sem_segundos(self):
        status, body = list_orders({"inicio": "2026-12-01T14:00", "fim": "2026-12-01T18:00"})
        self.assertEqual(status, 200)
        self.assertEqual([o["id"] for o in body["pedidos"]], [2])

    def test_fim_anterior_ao_inicio_devolve_400(self):
        status, body = list_orders({"inicio": "2026-12-02", "fim": "2026-12-01"})
        self.assertEqual(status, 400)
        self.assertEqual(body["erro"], "fim anterior ao inicio")

    def test_formato_invalido_devolve_400(self):
        for campo in ("inicio", "fim"):
            status, body = list_orders({campo: "abc"})
            self.assertEqual(status, 400)
            self.assertIn("erro", body)

    def test_somente_inicio(self):
        status, body = list_orders({"inicio": "2026-12-02"})
        self.assertEqual(status, 200)
        self.assertEqual([o["id"] for o in body["pedidos"]], [4])

    def test_somente_fim(self):
        status, body = list_orders({"fim": "2026-11-30"})
        self.assertEqual(status, 200)
        self.assertEqual([o["id"] for o in body["pedidos"]], [1])

    def test_inicio_igual_fim_com_data_hora_identica(self):
        status, body = list_orders({"inicio": "2026-12-01T14:40:00", "fim": "2026-12-01T14:40:00"})
        self.assertEqual(status, 200)
        self.assertEqual([o["id"] for o in body["pedidos"]], [2])

    def test_fim_anterior_ao_inicio_no_mesmo_dia_com_data_hora(self):
        status, body = list_orders({"inicio": "2026-12-01T12:00:00", "fim": "2026-12-01T10:00:00"})
        self.assertEqual(status, 400)
        self.assertEqual(body["erro"], "fim anterior ao inicio")

    def test_data_impossivel_no_inicio_devolve_400(self):
        status, body = list_orders({"inicio": "2026-13-45"})
        self.assertEqual(status, 400)
        self.assertIn("erro", body)

    def test_data_hora_malformada_no_fim_devolve_400(self):
        status, body = list_orders({"fim": "2026-12-01Tabc"})
        self.assertEqual(status, 400)
        self.assertIn("erro", body)


if __name__ == "__main__":
    unittest.main()
