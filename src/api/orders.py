"""API de pedidos (demo). Logica pura para ser testavel sem servidor."""
from datetime import datetime, time

ORDERS = [
    {"id": 1, "cliente": "Ana",   "criado_em": "2026-11-30T09:15:00", "total": 120.0},
    {"id": 2, "cliente": "Bruno", "criado_em": "2026-12-01T14:40:00", "total": 89.9},
    {"id": 3, "cliente": "Carla", "criado_em": "2026-12-01T18:05:00", "total": 310.0},
    {"id": 4, "cliente": "Davi",  "criado_em": "2026-12-02T08:30:00", "total": 45.5},
]


def _parse(valor, fim=False):
    """Converte 'YYYY-MM-DD' ou 'YYYY-MM-DDTHH:MM[:SS]' em datetime.

    Data so com o dia: inicio -> 00:00:00; fim -> 23:59:59.
    Formato invalido levanta ValueError (mensagem em portugues).
    """
    texto = valor.strip() if isinstance(valor, str) else valor
    if not isinstance(texto, str) or not texto:
        raise ValueError("data invalida: valor vazio")
    if "T" in texto:
        for formato in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                return datetime.strptime(texto, formato)
            except ValueError:
                continue
    else:
        try:
            dia = datetime.strptime(texto, "%Y-%m-%d").date()
            return datetime.combine(dia, time(23, 59, 59) if fim else time(0, 0, 0))
        except ValueError:
            pass
    raise ValueError(
        f"formato de data invalido: '{valor}' "
        "(use YYYY-MM-DD ou YYYY-MM-DDTHH:MM[:SS])"
    )


def list_orders(query):
    """query: dict com 'inicio' e 'fim' opcionais. Retorna (status, corpo)."""
    inicio_txt, fim_txt = query.get("inicio"), query.get("fim")
    try:
        inicio = _parse(inicio_txt) if inicio_txt else None
        fim = _parse(fim_txt, fim=True) if fim_txt else None
    except ValueError as exc:
        return 400, {"erro": str(exc)}
    if inicio and fim and fim < inicio:
        return 400, {"erro": "fim anterior ao inicio"}
    items = ORDERS
    if inicio:
        items = [o for o in items if datetime.fromisoformat(o["criado_em"]) >= inicio]
    if fim:
        items = [o for o in items if datetime.fromisoformat(o["criado_em"]) <= fim]
    return 200, {"pedidos": items}
