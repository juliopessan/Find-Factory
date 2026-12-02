"""Testes do reforco da Find Factory: CLI, hooks, MCP e concorrencia."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTORY_PY = ROOT / "factory" / "factory.py"
MCP_PY = ROOT / "factory" / "mcp_server.py"
HOOKS = ROOT / ".claude" / "hooks"
sys.path.insert(0, str(ROOT / "factory"))
import factory as F  # noqa: E402


# --------------------------------------------------------------- em processo
class Core(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        F.ROOT, F.LOCK, F.DISPATCH = self.tmp, self.tmp / ".lock", self.tmp / "dispatch.jsonl"
        F.CARDS, F.SPECS, F.REPORTS, F.TRAIL = (self.tmp / "cards", self.tmp / "specs",
                                                self.tmp / "reports", self.tmp / "trail.jsonl")

    def cli(self, *a):
        return F.main(list(a))

    def card(self, slices=("backend:src/api/",), to="build"):
        self.cli("open", "--title", "t", "--request", "r", "--criterion", "c")
        cid = sorted(p.stem for p in F.CARDS.glob("*.json"))[-1]
        self.cli("triage", cid)
        self.cli("gate", cid, "implementation", "suspend")
        self.cli("gate", cid, "implementation", "approve", "--by", "joana")
        self.cli("plan", cid, *[x for s in slices for x in ("--slice", s)])
        if to == "build":
            self.cli("move", cid, "build")
        return cid

    # trilha
    def test_trail_chain_ok_and_detects_tampering(self):
        cid = self.card()
        self.assertTrue(F.verify_trail()["ok"])
        lines = F.TRAIL.read_text().splitlines()
        row = json.loads(lines[1]); row["detail"] = "adulterado"
        lines[1] = json.dumps(row, ensure_ascii=False)
        F.TRAIL.write_text("\n".join(lines) + "\n")
        self.assertFalse(F.verify_trail()["ok"])
        self.assertEqual(self.cli("verify-trail"), 1)

    def test_trail_detects_removed_line(self):
        self.card()
        lines = F.TRAIL.read_text().splitlines()
        del lines[2]
        F.TRAIL.write_text("\n".join(lines) + "\n")
        self.assertFalse(F.verify_trail()["ok"])

    # evidencia
    def test_evidence_kind_rules(self):
        cid = self.card()
        c = F.load(cid)
        with self.assertRaises(F.FactoryError):
            F.add_evidence(c, "x", "PASS", ref="")
        with self.assertRaises(F.FactoryError):  # kind=ci exige URL
            F.add_evidence(c, "x", "PASS", ref="commit abc", kind="ci")
        with self.assertRaises(F.FactoryError):
            F.add_evidence(c, "x", "PASS", ref="r", kind="inventado")

    def test_product_tests_cannot_pass_by_reading_or_operator(self):
        c = F.load(self.card())
        for kind in ("read", "operator"):
            self.assertEqual(F.add_evidence(c, "product-tests", "PASS", ref="algo", kind=kind), "NOT_RUN")
        self.assertEqual(F.add_evidence(c, "product-tests", "PASS", ref="https://ci/run/1", kind="ci"), "PASS")

    def test_outcome_rules(self):
        c = F.load(self.card())
        self.assertEqual(F.outcome(c), "aceito-com-ressalvas")  # sem execucao observada
        F.add_evidence(c, "lint", "PASS", ref="https://ci/1", kind="ci")
        self.assertEqual(F.outcome(c), "aceito")
        F.add_evidence(c, "product-tests", "NOT_RUN")
        self.assertEqual(F.outcome(c), "aceito-com-ressalvas")
        F.add_evidence(c, "e2e", "FAIL", "quebrou")
        self.assertEqual(F.outcome(c), "reprovado")
        F.add_evidence(c, "e2e", "PASS", ref="https://ci/2", kind="ci")  # corrigido: substitui o FAIL
        self.assertEqual(F.outcome(c), "aceito-com-ressalvas")

    def test_done_refused_while_fail_is_current(self):
        cid = self.card()
        self.cli("move", cid, "qa")
        c = F.load(cid); F.add_evidence(c, "x", "FAIL", "ruim"); F.save(c)
        self.cli("move", cid, "review")
        for g in ("merge", "release"):
            self.cli("gate", cid, g, "suspend"); self.cli("gate", cid, g, "approve", "--by", "joana")
        self.cli("delivery", cid, "--kind", "draft-pr", "--url", "https://x/1")
        self.assertEqual(self.cli("move", cid, "done"), 1)

    # gates e plano
    def test_agent_cannot_approve_gate(self):
        self.cli("open", "--title", "t", "--request", "r", "--criterion", "c")
        self.cli("triage", "FF-001")
        self.cli("gate", "FF-001", "implementation", "suspend")
        for role in ("qa", "chief-of-staff", "Builder"):
            self.assertEqual(self.cli("gate", "FF-001", "implementation", "approve", "--by", role), 1)
        self.assertEqual(self.cli("gate", "FF-001", "implementation", "approve", "--by", "joana"), 0)

    def test_plan_rejects_forbidden_areas(self):
        self.cli("open", "--title", "t", "--request", "r", "--criterion", "c")
        self.cli("triage", "FF-001")
        self.cli("gate", "FF-001", "implementation", "suspend")
        self.cli("gate", "FF-001", "implementation", "approve", "--by", "joana")
        for bad in (".claude/", "factory/cards/", ".git/hooks"):
            self.assertEqual(self.cli("plan", "FF-001", "--slice", f"backend:{bad}"), 1)

    # escopo
    def test_scope_violations(self):
        c = F.load(self.card(("backend:src/api/,tests/test_orders.py", "frontend:src/ui/")))
        ok = ["src/api/x.py", "tests/test_orders.py", "src/ui/a/b.js", "./src/api/y.py"]
        self.assertEqual(F.scope_violations(c, ok), [])
        for bad in ["src/other.py", "tests/test_other.py", ".claude/settings.json", "factory/factory.py",
                    ".git/config", "../etc/passwd", "src/api/../../x", "/etc/passwd", "src/apix/z.py"]:
            self.assertTrue(F.scope_violations(c, [bad]), bad)

    # ingest
    def test_ingest_rules(self):
        cid = self.card()
        with self.assertRaises(F.FactoryError):  # builder nao declara PASS
            F.ingest(cid, {"card": cid, "role": "builder", "checks": [{"check": "t", "status": "PASS", "ref": "x"}]})
        with self.assertRaises(F.FactoryError):  # security nao declara execucao (ci)
            F.ingest(cid, {"card": cid, "role": "security", "checks": [{"check": "s", "status": "PASS", "kind": "ci", "ref": "https://x"}]})
        with self.assertRaises(F.FactoryError):  # papel invalido
            F.ingest(cid, {"card": cid, "role": "hacker", "checks": []})
        with self.assertRaises(F.FactoryError):  # files_changed so builder
            F.ingest(cid, {"card": cid, "role": "qa", "files_changed": ["src/api/a.py"]})
        r = F.ingest(cid, {"card": cid, "role": "qa", "checks": [{"check": "lido", "status": "PASS", "kind": "read", "ref": "commit abc"},
                                                     {"check": "product-tests", "status": "NOT_RUN"}],
                           "findings": [{"severity": "low", "where": "a.py:1", "text": "nit"}]})
        self.assertEqual([x["status"] for x in r["recorded"]], ["PASS", "NOT_RUN"])

    def test_ingest_builder_scope_violation_becomes_fail(self):
        cid = self.card()
        r = F.ingest(cid, {"card": cid, "role": "builder", "files_changed": ["src/api/a.py", "src/ui/b.js", ".claude/settings.json"]})
        self.assertEqual(len(r["scope_violations"]), 2)
        self.assertEqual(F.outcome(F.load(cid)), "reprovado")
        ok = F.ingest(cid, {"card": cid, "role": "builder", "files_changed": ["src/api/a.py"]})
        self.assertEqual(ok["scope_violations"], [])

    # retentativas
    def test_rework_limit_blocks(self):
        cid = self.card()
        for i in (1, 2):
            self.cli("move", cid, "qa")
            self.assertEqual(self.cli("rework", cid, "--reason", f"falha {i}"), 0)
            self.assertEqual(F.load(cid)["column"], "build")
        self.cli("move", cid, "qa")
        self.cli("rework", cid, "--reason", "falha 3")
        c = F.load(cid)
        self.assertEqual(c["column"], "blocked")
        self.assertIn("retentativas", c["blocked_reason"])

    def test_rework_only_from_qa_or_review(self):
        cid = self.card()
        self.assertEqual(self.cli("rework", cid, "--reason", "x"), 1)


# ------------------------------------------------------------- subprocessos
class Proc(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()) / "factory"
        self.env = {**os.environ, "FACTORY_HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(ROOT)}

    def cli(self, *a, check=True):
        r = subprocess.run([sys.executable, str(FACTORY_PY), *a], capture_output=True, text=True, env=self.env)
        if check and r.returncode:
            self.fail(f"{a}: {r.stderr}")
        return r

    def build_card(self, slices=("backend:src/api/",)):
        self.cli("open", "--title", "t", "--request", "r", "--criterion", "c")
        self.cli("triage", "FF-001")
        self.cli("gate", "FF-001", "implementation", "suspend")
        self.cli("gate", "FF-001", "implementation", "approve", "--by", "joana")
        self.cli("plan", "FF-001", *[x for s in slices for x in ("--slice", s)])
        self.cli("move", "FF-001", "build")

    def hook(self, name, payload, *args):
        r = subprocess.run([sys.executable, str(HOOKS / name), *args], input=json.dumps(payload),
                           capture_output=True, text=True, env=self.env)
        return r.returncode, r.stdout, r.stderr


class TestConcurrency(Proc):
    def test_parallel_writers_keep_state_and_chain_intact(self):
        self.build_card()
        n = 12

        def one(i):
            return self.cli("evidence", "FF-001", "--check", f"c{i}", "--status", "NOT_RUN").returncode
        with ThreadPoolExecutor(max_workers=n) as ex:
            self.assertEqual(sum(ex.map(one, range(n))), 0)
        card = json.loads((self.home / "cards" / "FF-001.json").read_text())
        self.assertEqual(len(card["evidence"]), n)  # nenhuma escrita perdida
        self.assertTrue(json.loads(self.cli("verify-trail").stdout)["ok"])


class TestBashGuard(Proc):
    DENY = [
        "git push --force origin factory/FF-001", "git push -f origin x", "git push origin main",
        "git push origin HEAD:main", "git push origin HEAD:refs/heads/master", "git push origin +feature",
        "git -C /tmp/x push --force-with-lease origin y", "git push --delete origin factory/FF-001",
        "gh pr merge 2 --squash", "gh pr ready 2", "gh pr review 2 --approve",
        "gh pr create --title x --body y", "gh api repos/o/r/pulls/2/merge -X PUT",
        "gh api repos/o/r/pulls/2/ccr/auto_merge -X PUT", "gh api repos/o/r/pulls -f draft=false -f title=x",
        "gh api repos/o/r/pulls/2/reviews -f event=APPROVE", "git merge main", "git -C /w merge feature",
        "bash -c 'git push --force origin x'", "eval \"gh pr merge 2\"",
        "echo '{}' > factory/cards/FF-001.json", "sed -i s/a/b/ factory/trail.jsonl", "rm -rf factory/cards",
        "cp /tmp/x.json factory/cards/FF-001.json", "tee -a factory/trail.jsonl", "rm -rf .git",
        "curl -H 'Authorization: token ghp_" + "a" * 36 + "' https://api.github.com",
        "gh api -X DELETE repos/o/r/git/refs/heads/main",
        "gh api repos/o/r/pulls -f 'draft=false' -f title=x", "gh api repos/o/r/pulls/2/reviews -f 'event=APPROVE'",
        "curl -X POST -d '{\"draft\": false}' https://api.github.com/repos/o/r/pulls",
        "gh api graphql -f query=\"mutation { enablePullRequestAutoMerge(input:{}) { clientMutationId } }\"",
        "gh api graphql -f query='mutation { mergePullRequest(input:{pullRequestId:\"x\"}) { clientMutationId } }'",
    ]
    ALLOW = [
        "git push -u origin factory/FF-001", "git push origin factory/main-fix", "git status",
        "gh pr create --draft --title x --body y", "gh pr create -d --title x",
        "python3 factory/factory.py report FF-001 >/dev/null; cat factory/reports/FF-001.md",
        "sed -n '1,45p' factory/reports/FF-001.md", "cat factory/trail.jsonl",
        "git commit -m \"nao usar git push --force nem gh pr merge\"",
        "git commit -m \"$(cat <<'EOF'\nfix: texto cita git push --force e gh pr merge\nEOF\n)\"",
        "git checkout -b feat/merge-x", "gh api repos/o/r/issues -f title=x -F body=@/tmp/b.md",
        "gh api repos/o/r/issues/2/comments -F body=@/tmp/c.md", "gh pr comment 2 --body-file /tmp/c.md",
        "python3 -m unittest tests.test_orders", "git diff main...HEAD",
        "git commit -m 'docs: nota sobre mergePullRequest e draft=false nos hooks'",
        "gh api repos/o/r/pulls -f title=x -f head=factory/FF-001 -f base=main -F draft=true",
        "python3 factory/factory.py --actor julio gate FF-001 merge approve --by julio",
    ]

    def test_denied(self):
        for cmd in self.DENY:
            rc, _, err = self.hook("bash_guard.py", {"tool_input": {"command": cmd}, "cwd": str(ROOT)})
            self.assertEqual(rc, 2, f"deveria bloquear: {cmd}")
            self.assertIn("BLOQUEADO", err)

    def test_allowed(self):
        for cmd in self.ALLOW:
            rc, _, err = self.hook("bash_guard.py", {"tool_input": {"command": cmd}, "cwd": str(ROOT)})
            self.assertEqual(rc, 0, f"nao deveria bloquear: {cmd}\n{err}")

    def test_push_without_refspec_on_protected_branch(self):
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        rc, _, _ = self.hook("bash_guard.py", {"tool_input": {"command": "git push"}, "cwd": str(repo)})
        self.assertEqual(rc, 2)
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-b", "factory/FF-001"], check=True)
        rc, _, _ = self.hook("bash_guard.py", {"tool_input": {"command": "git push"}, "cwd": str(repo)})
        self.assertEqual(rc, 0)


class TestScopeGuard(Proc):
    def setUp(self):
        super().setUp()
        self.build_card(("backend:src/api/,tests/test_orders.py", "frontend:src/ui/"))
        self.work = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        subprocess.run(["git", "-C", str(self.work), "checkout", "-q", "-b", "factory/FF-001"], check=True)

    def write(self, rel, tool="Write"):
        return self.hook("scope_guard.py", {"tool_name": tool, "tool_input": {"file_path": str(self.work / rel)}, "cwd": str(self.work)})

    def test_allows_inside_slices(self):
        for rel in ("src/api/orders.py", "src/ui/a/b.js", "tests/test_orders.py"):
            self.assertEqual(self.write(rel)[0], 0, rel)
        self.assertEqual(self.write("src/api/x.py", "Edit")[0], 0)

    def test_denies_outside_slices_and_forbidden_areas(self):
        for rel in ("src/other.py", "tests/test_other.py", ".claude/settings.json", "factory/factory.py",
                    ".claude/hooks/bash_guard.py", "README.md"):
            rc, _, err = self.write(rel)
            self.assertEqual(rc, 2, rel)
            self.assertIn("BLOQUEADO", err)

    def test_denies_when_card_not_in_build(self):
        self.cli("move", "FF-001", "qa")
        self.assertEqual(self.write("src/api/orders.py")[0], 2)

    def test_denies_branch_without_card(self):
        subprocess.run(["git", "-C", str(self.work), "checkout", "-q", "-b", "factory/FF-099"], check=True)
        self.assertEqual(self.write("src/api/orders.py")[0], 2)

    def test_state_is_never_writable_by_tools(self):
        for p in (self.home / "cards" / "FF-001.json", self.home / "trail.jsonl",
                  self.home / "specs" / "x.md", self.home / "reports" / "x.md"):
            rc, _, _ = self.hook("scope_guard.py", {"tool_name": "Write", "tool_input": {"file_path": str(p)}, "cwd": str(self.work)})
            self.assertEqual(rc, 2, str(p))

    def test_non_card_branch_is_free_outside_state(self):
        other = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", "-b", "factory/hardening", str(other)], check=True)
        rc, _, _ = self.hook("scope_guard.py", {"tool_name": "Write", "tool_input": {"file_path": str(other / ".claude/x")}, "cwd": str(other)})
        self.assertEqual(rc, 0)


class TestOtherHooks(Proc):
    def test_prompt_guard(self):
        self.assertEqual(self.hook("prompt_guard.py", {"prompt": "token ghp_" + "b" * 36})[0], 2)
        self.assertEqual(self.hook("prompt_guard.py", {"prompt": "AKIA" + "A" * 16})[0], 2)
        self.assertEqual(self.hook("prompt_guard.py", {"prompt": "filtro de datas com hora"})[0], 0)

    def test_session_start_reports_pending_gate(self):
        self.cli("open", "--title", "Titulo", "--request", "r", "--criterion", "c")
        self.cli("triage", "FF-001")
        self.cli("gate", "FF-001", "implementation", "suspend")
        rc, out, _ = self.hook("session_start.py", {})
        self.assertEqual(rc, 0)
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("FF-001", ctx)
        self.assertIn("AGUARDA", ctx)

    def test_dispatch_log_and_stats(self):
        for ev, aid in (("start", "a"), ("start", "b"), ("stop", "a"), ("stop", "b")):
            self.hook("dispatch_log.py", {"agent_id": aid, "agent_type": "builder"}, ev)
        stats = json.loads(self.cli("stats").stdout)["dispatch"]
        self.assertEqual((stats["dispatches"], stats["peak_parallel"]), (2, 2))


class TestMcp(Proc):
    def rpc(self, messages):
        inp = "\n".join(json.dumps(m) for m in messages) + "\n"
        r = subprocess.run([sys.executable, str(MCP_PY)], input=inp, capture_output=True, text=True, env=self.env, timeout=30)
        return [json.loads(l) for l in r.stdout.splitlines() if l.strip()]

    @staticmethod
    def call(i, name, args=None):
        return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}

    def test_protocol_and_tools(self):
        self.build_card()
        out = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            self.call(3, "factory_board"),
            self.call(4, "factory_card", {"id": "FF-001"}),
            self.call(5, "factory_scope_check", {"id": "FF-001", "paths": ["src/api/a.py", "src/ui/b.js"]}),
            self.call(6, "factory_ingest_report", {"id": "FF-001", "report": {"card": "FF-001", "role": "qa", "checks": [
                {"check": "lido", "status": "PASS", "kind": "read", "ref": "commit abc"}]}}),
            self.call(7, "factory_ingest_report", {"id": "FF-001", "report": {"card": "FF-001", "role": "builder", "checks": [
                {"check": "x", "status": "PASS", "ref": "r"}]}}),
            self.call(8, "factory_card", {"id": "FF-404"}),
            self.call(9, "factory_verify_trail"),
            self.call(10, "inexistente"),
            {"jsonrpc": "2.0", "id": 11, "method": "nao/existe"},
        ])
        by_id = {m["id"]: m for m in out}
        self.assertEqual(len(out), 11)  # 11 requisicoes com id; a notificacao nao gera resposta
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "factory")
        names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertIn("factory_ingest_report", names)
        for forbidden in ("gate", "approve", "open", "merge", "move", "delivery"):
            self.assertFalse(any(forbidden in n for n in names), forbidden)
        text = lambda i: json.loads(by_id[i]["result"]["content"][0]["text"])
        self.assertEqual(text(3)["build"][0]["id"], "FF-001")
        self.assertEqual(text(4)["column"], "build")
        self.assertFalse(text(5)["ok"])
        self.assertEqual(text(5)["violations"], ["src/ui/b.js (fora das fatias)"])
        self.assertEqual(text(6)["recorded"][0]["status"], "PASS")
        for i in (7, 8, 10):
            self.assertTrue(by_id[i]["result"]["isError"], i)
        self.assertTrue(text(9)["ok"])
        self.assertEqual(by_id[11]["error"]["code"], -32601)

    def test_invalid_json_does_not_crash(self):
        r = subprocess.run([sys.executable, str(MCP_PY)], input="{nao json\n", capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(json.loads(r.stdout.splitlines()[0])["error"]["code"], -32700)


if __name__ == "__main__":
    unittest.main()
