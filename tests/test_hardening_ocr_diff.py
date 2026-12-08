"""Endurecimento do patch protegido (FF-001/FF-002/FF-003): guard do ocr e parser/derivacao do diff."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "bash_guard.py"
sys.path.insert(0, str(ROOT / "factory"))
import factory as F  # noqa: E402


def guard(cmd, role="pr-review", strict=True):
    env = {**os.environ, "FACTORY_HOME": str(ROOT / "factory"), "CLAUDE_PROJECT_DIR": str(ROOT)}
    env.pop("FACTORY_BASH_MODE", None)
    payload = {"tool_input": {"command": cmd}, "cwd": str(ROOT)}
    if strict:
        payload.update(agent_id="a", agent_type=role)
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True,
                          text=True, env=env, timeout=60).returncode


class OcrGuard(unittest.TestCase):
    def test_allowed(self):
        for c in ("ocr delegate preview", "ocr delegate rule src/a.py docs/specs/x.md"):
            self.assertEqual(guard(c), 0, c)

    def test_denied_executable_path(self):
        for c in ("./ocr delegate preview", "src/ocr delegate preview", "/usr/bin/ocr delegate preview",
                  "node_modules/.bin/ocr delegate rule src/a.py"):
            self.assertEqual(guard(c), 2, c)

    def test_denied_rule_arguments(self):
        for c in ("ocr delegate rule .en?", "ocr delegate rule .e*", "ocr delegate rule {.env,x}",
                  "ocr delegate rule ~/x", "ocr delegate rule -x", "ocr delegate rule /etc/passwd",
                  "ocr delegate rule ../x", "ocr delegate rule .env", "ocr delegate preview --output x",
                  "ocr delegate rule src/[a].py"):
            self.assertEqual(guard(c), 2, c)

    def test_denied_symlink_out_of_project(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            link = Path(d) / "ln"
            try:
                link.symlink_to("/etc/hostname")
            except OSError:
                self.skipTest("sem symlink")
            self.assertEqual(guard("ocr delegate rule " + os.path.relpath(link, ROOT)), 2)

    def test_main_mode_denies_native(self):
        for c in ("ocr review", "ocr scan", "ocr config provider", "src/ocr review"):
            self.assertEqual(guard(c, strict=False), 2, c)
        self.assertEqual(guard("ocr delegate preview", strict=False), 0)


DIFF_FORGED = """diff --git a/src/a.py b/src/a.py
--- a/src/a.py
+++ b/src/a.py
@@ -1,1 +1,3 @@
 keep
+++ b/x
+real
"""
DIFF_QUOTED = """diff --git "a/x y.py" "b/x y.py"
--- "a/x y.py"
+++ "b/x y.py"
@@ -1 +1,2 @@
 a
+b
"""


class DiffParser(unittest.TestCase):
    def test_forged_header_inside_hunk_ignored(self):
        r = F.diff_new_ranges(DIFF_FORGED)
        self.assertEqual(set(r), {"src/a.py"})
        self.assertEqual(r["src/a.py"], [(1, 3)])

    def test_quoted_path(self):
        self.assertEqual(F.diff_new_ranges(DIFF_QUOTED), {"x y.py": [(1, 2)]})

    def test_deleted_and_binary_files_count_as_covered(self):
        d = ("diff --git a/gone.py b/gone.py\ndeleted file mode 100644\n--- a/gone.py\n+++ /dev/null\n"
             "@@ -1,2 +0,0 @@\n-a\n-b\n"
             "diff --git a/img.png b/img.png\nBinary files a/img.png and b/img.png differ\n")
        self.assertEqual(F.diff_new_ranges(d), {"gone.py": [], "img.png": []})

    def test_empty_or_unrecognized_diff_refused(self):
        rep = {"role": "pr-review", "files_reviewed": []}
        for d in ("", "   \n", "diff --git x y\n"):
            with self.assertRaises(F.FactoryError):
                F.check_review_against_diff(rep, d)

    def test_where_must_be_file_line_or_empty(self):
        ok = {"role": "pr-review", "files_reviewed": ["x y.py"], "findings": [{"where": "", "text": "geral"}]}
        F.check_review_against_diff(ok, DIFF_QUOTED)
        for w in ("x y.py", "x y.py L2", "x y.py:2 (nota)"):
            bad = {"role": "pr-review", "files_reviewed": ["x y.py"], "findings": [{"where": w, "text": "t"}]}
            with self.assertRaises(F.FactoryError, msg=w):
                F.check_review_against_diff(bad, DIFF_QUOTED)
        F.check_review_against_diff({"role": "pr-review", "files_reviewed": ["x y.py"],
                                     "findings": [{"where": "x y.py:2", "text": "t"}]}, DIFF_QUOTED)


class DeriveDiff(unittest.TestCase):
    def git(self, *a):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.email=a@b", "-c", "user.name=t", *a],
                       check=True, capture_output=True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / "a.py").write_text("x\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.git("checkout", "-q", "-b", "factory/FF-001")
        (self.repo / "a.py").write_text("x\ny\n")
        self.git("commit", "-qam", "change")
        st = self.tmp / "state"
        st.mkdir()
        (st / "config.json").write_text(json.dumps({"review_diff_from_branch": True, "base_branch": "main"}))
        F.ROOT, F.LOCK, F.DISPATCH = st, st / ".lock", st / "dispatch.jsonl"
        F.CARDS, F.SPECS, F.REPORTS, F.TRAIL = st / "cards", st / "specs", st / "reports", st / "trail.jsonl"
        F.REPO = self.repo
        F.main(["open", "--title", "t", "--request", "r", "--criterion", "c"])

    def report(self, files):
        return {"role": "pr-review", "card": "FF-001", "files_reviewed": files,
                "checks": [{"check": "revisao", "status": "NOT_RUN", "kind": "read"}]}

    def test_diff_is_derived_from_branch(self):
        self.assertIn("a.py", F.review_diff_for("FF-001"))

    def test_caller_diff_is_ignored(self):
        forged = "diff --git a/zzz b/zzz\n+++ b/zzz\n@@ -0,0 +1 @@\n+z\n"
        with self.assertRaises(F.FactoryError):  # cobre zzz (forjado) mas nao a.py (real)
            F.ingest("FF-001", self.report(["zzz"]), diff=forged)
        F.ingest("FF-001", self.report(["a.py"]), diff="")  # diff do chamador vazio e irrelevante

    def test_missing_branch_refused(self):
        self.git("checkout", "-q", "main")
        self.git("branch", "-D", "factory/FF-001")
        with self.assertRaises(F.FactoryError):
            F.ingest("FF-001", self.report(["a.py"]))


if __name__ == "__main__":
    unittest.main()
