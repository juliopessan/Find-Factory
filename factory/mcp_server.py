#!/usr/bin/env python3
"""Servidor MCP (stdio, JSON-RPC 2.0, so biblioteca padrao) da Find Factory.

Da aos agentes ferramentas TIPADAS em vez de strings de shell. Escrita limitada a `ingest`
(relatorio estruturado). De proposito NAO expoe: abrir card, aprovar/recusar gate, mover coluna,
entrega ou merge. Isso continua so com o chief-of-staff (CLI) e com o humano (regra `ask`).
"""
import json
import sys

import factory as F

PROTOCOL = "2025-06-18"
OBJ = {"type": "object"}

TOOLS = {
    "factory_board": ("Quadro: cards por coluna, com gates e tentativas.", {"type": "object", "properties": {}}),
    "factory_card": ("Card completo (criterios, fatias, gates, evidencia, entrega).",
                     {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}),
    "factory_trail": ("Ultimas linhas da trilha de auditoria (opcionalmente de um card).",
                      {"type": "object", "properties": {"card": {"type": "string"}, "limit": {"type": "integer"}}}),
    "factory_wave": ("Proxima onda: ate 5 cards prontos, aprovados e sem caminhos em comum.",
                     {"type": "object", "properties": {}}),
    "factory_scope_check": ("Confere se caminhos estao dentro das fatias do card (e fora de factory/, .claude/, .git/).",
                            {"type": "object", "properties": {"id": {"type": "string"},
                             "paths": {"type": "array", "items": {"type": "string"}}}, "required": ["id", "paths"]}),
    "factory_ingest_report": ("Registra o relatorio estruturado de um agente (docs/specs/agent-report.schema.json): "
                              "evidencias tipadas, achados e arquivos do builder, com checagem de escopo.",
                              {"type": "object", "properties": {"id": {"type": "string"}, "report": OBJ},
                               "required": ["id", "report"]}),
    "factory_verify_trail": ("Verifica a cadeia de hashes da trilha (detecta linha alterada/removida).",
                             {"type": "object", "properties": {}}),
    "factory_stats": ("Cards por coluna, despachos de subagentes, paralelismo de pico e duracao media.",
                      {"type": "object", "properties": {}}),
}


def call(name, args):
    if name == "factory_board":
        return F.board_data()
    if name == "factory_card":
        return F.load(args["id"])
    if name == "factory_trail":
        rows = [json.loads(l) for l in F._trail_lines()]
        if args.get("card"):
            rows = [r for r in rows if r["card"] == args["card"]]
        return rows[-int(args.get("limit", 30)):]
    if name == "factory_wave":
        return F.compute_wave()
    if name == "factory_scope_check":
        bad = F.scope_violations(F.load(args["id"]), args["paths"])
        return {"ok": not bad, "violations": bad}
    if name == "factory_ingest_report":
        with F.locked():
            return F.ingest(args["id"], args["report"])
    if name == "factory_verify_trail":
        return F.verify_trail()
    if name == "factory_stats":
        return {"dispatch": F.dispatch_stats(), "trail": F.verify_trail(), "board": {k: len(v) for k, v in F.board_data().items()}}
    raise F.FactoryError(f"ferramenta desconhecida: {name}")


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notificacao (ex.: notifications/initialized): sem resposta
        return None
    if method == "initialize":
        result = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", PROTOCOL),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "factory", "version": "1.0.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s) in TOOLS.items()]}
    elif method == "tools/call":
        p = msg.get("params") or {}
        try:
            out = call(p.get("name"), p.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]}
        except (F.FactoryError, KeyError, ValueError) as e:
            result = {"content": [{"type": "text", "text": f"ERRO: {e}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"metodo desconhecido: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line))
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON invalido"}}
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
