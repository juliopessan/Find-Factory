"""API de pedidos (demo). Logica pura para ser testavel sem servidor."""
from datetime import datetime

ORDERS = [
    {"id": 1, "cliente": "Ana",   "criado_em": "2026-11-30T09:15:00", "total": 120.0},
    {"id": 2, "cliente": "Bruno", "criado_em": "2026-12-01T14:40:00", "total": 89.9},
    {"id": 3, "cliente": "Carla", "criado_em": "2026-12-01T18:05:00", "total": 310.0},
    {"id": 4, "cliente": "Davi",  "criado_em": "2026-12-02T08:30:00", "total": 45.5},
]


def _parse(value):
    # Aceita apenas data-hora completa. Data so com o dia levanta ValueError.
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")


def list_orders(query):
    """query: dict com 'inicio' e 'fim' opcionais. Retorna (status, corpo)."""
    inicio, fim = query.get("inicio"), query.get("fim")
    items = ORDERS
    if inicio:
        items = [o for o in items if datetime.fromisoformat(o["criado_em"]) >= _parse(inicio)]
    if fim:
        items = [o for o in items if datetime.fromisoformat(o["criado_em"]) <= _parse(fim)]
    return 200, {"pedidos": items}
