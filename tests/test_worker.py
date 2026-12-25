"""The worker script against real temporary git repositories."""

import base64
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The exact text that the executable embeds.
WORKER = (Path(__file__).parents[1] / "src/worker_script.blood").read_text().split('r##"', 1)[1].rsplit('"##', 1)[0]
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class WorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name, "home")
        self.home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), **GIT_ENV}
        self.origin = Path(tmp.name, "origin")
        self.origin.mkdir()
        self.git(self.origin, "init", "-q")
        (self.origin / ".gitignore").write_text("*.log\n")
        (self.origin / "keep.txt").write_text("one\n")
        (self.origin / "gone.txt").write_text("bye\n")
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-qm", "base")
        self.sha = self.git(self.origin, "rev-parse", "HEAD").decode().strip()

    def git(self, cwd, *args, data=None):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, input=data, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def worker(self, command, ok=True, **params):
        result = subprocess.run([sys.executable, "-I", "-c", WORKER, command, json.dumps(params)],
                                env=self.env, capture_output=True, text=True)
        value = json.loads(result.stdout)
        self.assertEqual("error" not in value, ok, value)
        return value

    def checkout(self):
        made = self.worker("checkout", job="j", name="repo", origin=str(self.origin), sha=self.sha)
        return Path(made["checkout"]), made["base"]

    def patch(self, path, base):
        info = self.worker("patch", job="j", path=str(path), base=base)
        data = base64.b64decode(self.worker("read", job="j", offset=0, length=1 << 24)["data"])
        self.assertEqual((hashlib.sha256(data).hexdigest(), len(data)), (info["sha256"], info["size"]))
        return data

    def tree(self, path):
        self.git(path, "add", "-A", "-f")
        return self.git(path, "write-tree")

    def test_patch_rebuilds_the_tree(self):
        path, base = self.checkout()
        self.assertEqual(base, self.sha)
        (path / "keep.txt").write_text("two\n")
        self.git(path, "commit", "-qam", "agent commit")
        (path / "gone.txt").unlink()
        (path / "new file \u00e9.bin").write_bytes(bytes(range(256)) * 20)
        (path / "forced.log").write_text("forced\n")
        self.git(path, "add", "-f", "forced.log")
        (path / "link").symlink_to("keep.txt")
        before = self.git(path, "status", "--porcelain=v2")
        data = self.patch(path, base)
        self.assertEqual(self.git(path, "status", "--porcelain=v2"), before)
        self.assertEqual(self.patch(path, base), data)
        self.git(self.origin, "apply", "--binary", "-", data=data)
        self.assertEqual(self.tree(self.origin), self.tree(path))

    def test_user_config_does_not_change_the_patch(self):
        path, base = self.checkout()
        (path / "keep.txt").write_text("two\n")
        data = self.patch(path, base)
        for key, value in (("diff.noprefix", "true"), ("diff.external", "false"), ("color.ui", "always"),
                           ("diff.context", "9"), ("diff.algorithm", "patience")):
            self.git(path, "config", key, value)
        self.assertEqual(self.patch(path, base), data)

    def test_file_replaced_by_directory(self):
        path, base = self.checkout()
        (path / "gone.txt").unlink()
        (path / "gone.txt").mkdir()
        (path / "gone.txt/inner").write_text("x")
        self.git(self.origin, "apply", "-", data=self.patch(path, base))
        self.assertEqual(self.tree(self.origin), self.tree(path))

    def test_nested_repository_is_refused(self):
        path, base = self.checkout()
        self.git(path, "clone", "-q", str(self.origin), "nested")
        error = self.worker("patch", ok=False, job="j", path=str(path), base=base)["error"]
        self.assertIn("nested", error)

    def test_scratch(self):
        made = self.worker("checkout", job="j", name="scratch", origin=None, sha=None)
        path = Path(made["checkout"])
        self.assertEqual(self.patch(path, made["base"]), b"")
        (path / "a").write_text("a\n")
        self.git(path, "add", "a")
        self.git(path, "commit", "-qm", "first")
        (path / "b").write_text("b\n")
        data = self.patch(path, made["base"])
        self.assertIn(b"b/a\n", data)
        self.assertIn(b"b/b\n", data)

    def test_unknown_sha_is_refused(self):
        self.worker("checkout", ok=False, job="j", name="repo", origin=str(self.origin), sha="0" * 40)

    def test_activity(self):
        self.worker("activity", ok=False, job="j")
        data = self.home / ".t3/userdata"
        data.mkdir(parents=True)
        con = sqlite3.connect(data / "statev2.sqlite")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE orchestration_v2_projection_runs (status TEXT, completed_at TEXT)")
        for table in ("provider_turns", "run_attempts"):
            con.execute(f"CREATE TABLE orchestration_v2_projection_{table} (status TEXT)")
        con.commit()
        self.worker("activity", ok=False, job="j")  # workflow_runs is missing
        con.execute("CREATE TABLE workflow_runs (ended_at TEXT)")
        con.executemany("INSERT INTO orchestration_v2_projection_runs VALUES (?, '2020-01-01T00:00:00.000Z')",
                        [("completed",), ("failed",), ("cancelled",), ("canceled",), ("interrupted",), ("superseded",)])
        con.execute("INSERT INTO workflow_runs VALUES ('2030-01-01')")
        con.commit()
        self.assertEqual(self.worker("activity", job="j"), {"active": 0, "processes": [], "recent": False})
        con.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('something-new', '2999-01-01T00:00:00Z')")
        con.execute("INSERT INTO workflow_runs VALUES (NULL)")
        con.commit()
        result = self.worker("activity", job="j")
        self.assertEqual((result["active"], result["recent"]), (2, True))

        if sys.platform == "linux":
            path, _ = self.checkout()
            process = subprocess.Popen(["sleep", "60"], cwd=path)
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
            self.assertEqual(self.worker("activity", job="j")["processes"], ["sleep"])
            (self.home / ".boat-pool/j/t3.pid").write_text(str(process.pid))
            self.assertEqual(self.worker("activity", job="j")["processes"], [])

    def test_antigravity_uses_the_sign_in_of_the_template(self):
        token = self.home / ".gemini/antigravity-cli/antigravity-oauth-token"
        token.parent.mkdir(parents=True)
        token.write_text("t")
        self.worker("checkout", job="j", name="scratch", origin=None, sha=None, provider="antigravity")
        links = list((self.home / ".t3/userdata/providers/antigravity").rglob(token.name))
        self.assertEqual([p.resolve() for p in links], [token.resolve()])


if __name__ == "__main__":
    unittest.main()
