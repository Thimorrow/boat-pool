"""The built executable, with offline stand-ins for boat and t3 and with real git.

BOAT_POOL_BIN selects the executable; the default is build/boat-pool.
"""

import datetime
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BINARY = Path(os.environ.get("BOAT_POOL_BIN", HERE.parent / "build/boat-pool")).resolve()


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "boxes")
        self.home = Path(tmp.name, "home")
        self.root.mkdir()
        self.home.mkdir()
        self.env = {"PATH": f"{HERE / 'bin'}:{os.environ['PATH']}", "HOME": str(self.home),
                    "FAKE_ROOT": str(self.root), "GIT_CONFIG_NOSYSTEM": "1"}
        self.addCleanup(self.stop_processes)
        # A due template check would otherwise be part of every sweep.
        self.template(days=1)
        self.limits(canStart=True, subscriptionRemainingSeconds=100000)
        self.environments()
        self.cli("init", "--template", "bx_base", "--environment", "work")

    def stop_processes(self):
        pids = [int(p) for p in (self.root / "pids").read_text().split()] if (self.root / "pids").exists() else []
        pids += [json.loads(p.read_text()).get("tunnel_pid") for p in self.jobs_dir().glob("*/job.json")]
        for pid in filter(None, pids):
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def jobs_dir(self):
        return self.home / ".local/state/boat-pool/jobs"

    def limits(self, **values):
        (self.root / "limits.json").write_text(json.dumps(values))

    def environments(self, repos=(), **passes):
        passes = {"passSecrets": False, "passSandboxCredentials": False, "passGithub": True, **passes}
        (self.root / "environments.json").write_text(json.dumps(
            [{"name": name, "selectedRepositories": list(repos), "effective": passes} for name in ("work", "special")]))

    def ago(self, **delta):
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(**delta)).isoformat().replace("+00:00", "Z")

    def template(self, days):
        box = self.root / "bx_base"
        (box / ".local/bin").mkdir(parents=True, exist_ok=True)
        (box / ".local/bin/t3").touch(0o755)
        (box / "box.json").write_text(json.dumps({
            "id": "bx_base", "state": "archived", "labels": {}, "port": 1, "stoppedAt": self.ago(days=days),
            "snapshotVerifiedAt": self.ago(days=days), "stop": {"status": "completed"}}))

    def edit(self, path, **values):
        path.write_text(json.dumps({**json.loads(path.read_text()), **values}))

    def record(self, job):
        return self.jobs_dir() / job["job"] / "job.json"

    def box(self, job):
        return self.root / job["sandbox"] / "box.json"

    def sql(self, job, statement):
        con = sqlite3.connect(self.root / job["sandbox"] / ".t3/userdata/statev2.sqlite")
        con.execute(statement); con.commit(); con.close()

    def sweep(self):
        result = self.cli("sweep")
        return {s["job"]: s["action"] for s in result["swept"]} if result else {}

    def use_tailscale(self, mode=0o600):
        path = self.home / "tailscale.env"
        path.write_text("TS_CLIENT_ID=id\nTS_CLIENT_SECRET=SECRET\nTS_TAILNET_ID=tn-1\n")
        path.chmod(mode)
        self.cli("init", "--template", "bx_base", "--environment", "work", "--access", "full-access",
                 "--tailscale", str(path), "--force")

    def cli(self, *args, code=0):
        result = subprocess.run([BINARY, *args], env=self.env, umask=0o022,
                                capture_output=True, text=True, timeout=100)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("SECRET", result.stdout + result.stderr)
        return json.loads(result.stdout) if result.stdout else result.stderr

    def calls(self, name):
        path = self.root / "calls"
        calls = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [c for c in calls if c[0] == name]

    def links(self):
        return json.loads((self.root / "links.json").read_text())

    def scratch(self):
        return self.cli("start", "@scratch", "-", "codex")["jobs"][0]

    def test_life_cycle(self):
        jobs = self.cli("start", "@scratch", "-", "codex", "claudeAgent")["jobs"]
        self.assertEqual(len({j["sandbox"] for j in jobs}), 2)
        self.assertEqual(len(self.links()), 2)
        for job, call in zip(jobs, self.calls("fork")):
            self.assertEqual(call[1:7], ["bx_base", "--environment", "work", "--ttl", "7200", "--no-monitoring"])
            self.assertEqual(call[8:], ["pool=" + job["pool"], "--label", "job=" + job["job"]])
        for shown in self.cli("status")["jobs"]:
            self.assertEqual((shown["sandbox_state"], shown["tunnel"], shown["linked"]), ("ready", True, True))
        for path in self.jobs_dir().rglob("*"):
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)
            if path.is_file():
                self.assertNotIn(b"SECRET", path.read_bytes())

        job = jobs[0]
        name, checkout = job["job"], Path(job["checkout"])
        self.assertIn("no patch", self.cli("close", name, code=1))
        (checkout / "big").write_bytes(os.urandom(2_500_000))  # needs more than one chunk
        collected = self.cli("collect", name)
        subprocess.run(["git", "init", "-q", str(self.home / "copy")], check=True, env=self.env)
        subprocess.run(["git", "apply", collected["patch"]], cwd=self.home / "copy", check=True, env=self.env)
        self.assertEqual((self.home / "copy/big").read_bytes(), (checkout / "big").read_bytes())

        (checkout / "late").write_text("late\n")
        self.assertIn("changed", self.cli("close", name, code=1))
        self.cli("collect", name)
        with sqlite3.connect(self.root / job["sandbox"] / ".t3/userdata/statev2.sqlite") as con:
            con.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('running', NULL)")
        self.assertIn("active", self.cli("close", name, code=1))
        with sqlite3.connect(self.root / job["sandbox"] / ".t3/userdata/statev2.sqlite") as con:
            con.execute("UPDATE orchestration_v2_projection_runs SET status='completed'")
        self.assertEqual(self.calls("delete"), [])

        self.assertEqual(self.cli("close", name)["result"], "deleted")
        self.assertEqual(self.calls("delete"), [["delete", "--yes", job["sandbox"]]])
        self.assertEqual([e["environmentId"] for e in self.links()], [jobs[1]["environment"]])
        self.assertFalse(self.running(job["tunnel_pid"]))
        self.assertTrue(self.running(jobs[1]["tunnel_pid"]))
        self.assertTrue(Path(collected["patch"]).exists())
        self.assertIn("already closed", self.cli("close", name, code=1))

    def running(self, pid):
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return bool(state) and not state.startswith("Z")

    def test_template_with_t3_state_is_refused(self):
        (self.root / "same-id").touch()
        jobs = self.cli("start", "@scratch", "-", "codex", "claudeAgent", code=1)["jobs"]
        jobs.sort(key=lambda j: j["phase"] != "ready")  # either one can connect first
        self.assertEqual(jobs[0]["phase"], "ready")
        self.assertIn("template", jobs[1]["error"])
        self.cli("close", jobs[1]["job"], code=1)
        self.cli("collect", jobs[1]["job"])
        self.assertEqual(self.cli("close", jobs[1]["job"])["result"], "deleted")
        self.assertEqual([e["environmentId"] for e in self.links()], [jobs[0]["environment"]])

    def test_occupied_port_is_never_treated_as_our_tunnel(self):
        job = self.scratch()
        os.killpg(job["tunnel_pid"], signal.SIGKILL)
        while self.running(job["tunnel_pid"]):
            time.sleep(0.05)
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            other.bind(("127.0.0.1", job["port"]))
            other.listen()
            self.assertIn("in use", self.cli("reconnect", job["job"], code=1))
        self.assertEqual(self.cli("reconnect", job["job"])["port"], job["port"])

    def test_usage_errors(self):
        for args in ((), ("start", "@scratch"), ("close",), ("close", "a", "b"), ("init", "--template")):
            self.assertIn("usage:", self.cli(*args, code=2))
        self.assertIn("invalid job", self.cli("close", "../x", code=1))

    def test_github_checkout_is_pinned(self):
        origin = self.home / "origin"
        def git(*args):
            return subprocess.run(["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                   *args], check=True, env=self.env, capture_output=True, text=True).stdout.strip()
        subprocess.run(["git", "init", "-q", str(origin)], check=True, env=self.env)
        git("commit", "-q", "--allow-empty", "-m", "one")
        sha = git("rev-parse", "HEAD")
        git("commit", "-q", "--allow-empty", "-m", "two")
        # Route the GitHub address to the local repository; nothing uses the network.
        self.env |= {"GIT_CONFIG_GLOBAL": str(self.home / "gitconfig")}
        (self.home / "gitconfig").write_text(f'[url "{origin}"]\n\tinsteadOf = https://github.com/acme/tool.git\n')
        self.edit(self.home / ".config/boat-pool/config.json",
                  environments=[{"repo": "Acme/Tool", "environment": "special"}])
        job = self.cli("start", "acme/tool", sha, "antigravity")["jobs"][0]
        self.assertEqual(json.loads(self.box(job).read_text())["environment"], "special")
        self.assertEqual((job["base"], Path(job["checkout"]).name), (sha, "tool"))

    def test_reconnect_checks_identity_after_mount_change(self):
        job = self.scratch()
        Path(job["remote_state"], "t3.pid").write_text("999999999")
        self.assertEqual(self.cli("reconnect", job["job"])["environment"], job["environment"])
        record = self.jobs_dir() / job["job"] / "job.json"
        state = json.loads(record.read_text())
        state["environment"] = "unrelated"
        record.write_text(json.dumps(state))
        self.assertIn("another process", self.cli("reconnect", job["job"], code=1))
        self.assertEqual(self.calls("delete"), [])

    def test_reconnect_restores_tunnel_and_server(self):
        job = self.scratch()
        os.killpg(job["tunnel_pid"], signal.SIGKILL)
        os.killpg(int((self.root / "pids").read_text().split()[0]), signal.SIGKILL)
        self.assertFalse(self.cli("status")["jobs"][0]["tunnel"])
        again = self.cli("reconnect", job["job"])
        self.assertEqual((again["port"], again["environment"]), (job["port"], job["environment"]))
        self.assertNotEqual(again["tunnel_pid"], job["tunnel_pid"])
        self.assertEqual(len(self.links()), 1)
        self.assertEqual(self.cli("reconnect", job["job"])["tunnel_pid"], again["tunnel_pid"])

    def test_lost_fork_reply_is_recovered_by_label(self):
        (self.root / "lose-reply").touch()
        job = self.cli("start", "@scratch", "-", "codex", "claudeAgent", code=1)["jobs"][0]
        self.assertIsNone(job["sandbox"])
        self.assertEqual(len(self.calls("fork")), 1)
        self.assertEqual(self.cli("reconnect", job["job"])["phase"], "ready")

    def test_close_before_launch_needs_no_patch(self):
        (self.root / "lose-reply").touch()
        job = self.cli("start", "@scratch", "-", "codex", code=1)["jobs"][0]
        self.assertEqual(self.cli("close", job["job"])["result"], "deleted")

    def test_foreign_sandbox_is_never_deleted(self):
        job = self.scratch()
        self.cli("collect", job["job"])
        path = self.root / job["sandbox"] / "box.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "labels": {"pool": "other"}}))
        self.assertIn("ownership", self.cli("close", job["job"], code=1))
        self.assertEqual(self.calls("delete"), [])
        self.assertEqual(len(self.links()), 1)

    def test_idle_worker_is_saved_paused_and_resumed(self):
        job = self.scratch()
        name = job["job"]
        self.assertEqual(self.sweep(), {})  # just started
        Path(job["checkout"], "work").write_text("work\n")
        idle = {"active": self.ago(minutes=6)}
        self.edit(self.record(job), **idle)
        self.sql(job, "INSERT INTO orchestration_v2_projection_runs VALUES ('running', NULL)")
        self.assertEqual((self.sweep(), self.calls("stop")), ({}, []))  # busy
        self.assertEqual(self.sweep(), {})
        self.edit(self.record(job), **idle)
        self.sql(job, f"UPDATE orchestration_v2_projection_runs SET status='completed', completed_at='{self.ago(minutes=1)}'")
        self.assertEqual((self.sweep(), self.calls("stop")), ({}, []))  # finished a moment ago
        self.sql(job, f"UPDATE orchestration_v2_projection_runs SET completed_at='{self.ago(minutes=9)}'")
        self.assertEqual(self.sweep(), {name: "pausing"})
        self.assertEqual(self.calls("stop"), [["stop", job["sandbox"]]])
        self.assertEqual((self.links(), self.running(job["tunnel_pid"])), ([], False))
        self.assertEqual((self.sweep(), self.sweep()), ({name: "paused"}, {}))
        saved = json.loads(self.record(job).read_text())
        self.assertIn(b"work", Path(saved["patch"]).read_bytes())

        self.assertIn("reconnect", self.cli("close", name, code=1))
        again = self.cli("reconnect", name)
        self.assertEqual((again["phase"], again["environment"]), ("ready", job["environment"]))
        self.assertEqual(self.sweep(), {})
        # The automatic patch does not count as reviewed.
        self.assertIn("automatically", self.cli("close", name, code=1))
        self.cli("collect", name)
        self.assertEqual(self.cli("close", name)["result"], "deleted")

    def test_automatic_patch_keeps_a_matching_collect(self):
        job = self.scratch()
        self.cli("collect", job["job"])
        self.edit(self.record(job), active=self.ago(minutes=6))
        self.assertEqual(self.sweep(), {job["job"]: "pausing"})
        self.assertIsNotNone(json.loads(self.record(job).read_text())["collected"])

    def test_failed_backup_keeps_the_worker_running(self):
        job = self.scratch()
        Path(job["checkout"], "a").write_text("a\n")
        self.edit(self.record(job), active=self.ago(minutes=6))
        (self.root / "corrupt").touch()
        self.assertIn("SHA-256", self.sweep()[job["job"]])
        self.assertEqual((self.sweep(), self.calls("stop")), ({}, []))  # reported once
        self.assertIn("SHA-256", self.cli("status")["jobs"][0]["error"])
        (self.root / "corrupt").unlink()
        self.assertEqual(self.sweep(), {job["job"]: "pausing"})
        self.assertIsNone(self.cli("status")["jobs"][0]["error"])

    def test_touch_and_own_resume_restart_the_idle_time(self):
        job = self.scratch()
        self.edit(self.record(job), active=self.ago(minutes=6))
        self.cli("touch", job["job"])
        self.assertEqual(self.sweep(), {})
        self.edit(self.record(job), phase="paused", active=self.ago(minutes=60))
        self.assertEqual((self.sweep(), self.calls("stop")), ({job["job"]: "resumed"}, []))

    def test_only_busy_workers_are_extended(self):
        job = self.scratch()
        self.edit(self.box(job), archiveAfter=self.ago(minutes=-5))
        self.assertEqual(self.sweep(), {})
        self.sql(job, "INSERT INTO orchestration_v2_projection_provider_turns VALUES ('running')")
        self.assertEqual(self.sweep(), {job["job"]: "extended"})
        self.assertEqual(self.calls("extend"), [["extend", job["sandbox"], "--ttl", "7200"]])
        self.limits(canStart=True, subscriptionRemainingSeconds=60)
        self.assertIn("subscription", self.sweep()[job["job"]])
        self.assertEqual(len(self.calls("extend")), 1)

    def test_sweep_touches_only_own_sandboxes(self):
        job = self.scratch()
        self.edit(self.record(job), active=self.ago(minutes=6))
        self.edit(self.box(job), labels={"pool": "other"})
        self.assertIn("ownership", self.sweep()[job["job"]])
        self.assertEqual(self.calls("stop"), [])

    def test_template_is_refreshed_when_due(self):
        self.assertEqual(self.cli("maintain")["result"], "fresh")
        self.assertEqual(self.calls("resume"), [])
        self.template(days=13)
        self.assertEqual(self.sweep(), {"template": "refreshed"})
        self.assertEqual(self.calls("resume"), [["resume", "bx_base", "--ttl", "300", "--no-wait"]])
        self.template(days=13)
        self.assertEqual(self.sweep(), {})  # checked again only after twelve hours
        (self.root / "bx_base/.local/bin/t3").unlink()
        self.assertIn("no ~/.local/bin/t3", self.cli("maintain", code=1))
        self.assertEqual(self.calls("stop"), [["stop", "bx_base"]] * 2)
        self.limits(canStart=True, subscriptionRemainingSeconds=60)
        self.template(days=13)
        self.cli("maintain", code=1)
        self.assertEqual(len(self.calls("resume")), 2)

    def test_tailscale(self):
        self.use_tailscale()
        job = self.scratch()
        url = f"http://boat-{job['job']}.tail1.ts.net:3773"
        self.assertEqual((job["phase"], job["tunnel_pid"], self.calls("forward")), ("ready", None, []))
        self.assertEqual([(e["urls"], e["access"]) for e in self.links()], [([url + "/"], "full-access")])
        self.assertNotIn("tunnel", self.cli("status")["jobs"][0])
        for path in [*self.jobs_dir().rglob("*"), self.root / "calls"]:
            self.assertFalse(path.is_file() and b"SECRET" in path.read_bytes(), path)
        keys = [c for c in self.calls("curl") if c[1].endswith("/keys")]
        self.cli("reconnect", job["job"])  # still signed in, so no new key
        self.assertEqual([c for c in self.calls("curl") if c[1].endswith("/keys")], keys)

        self.edit(self.record(job), active=self.ago(minutes=6))
        self.assertEqual(self.sweep(), {job["job"]: "pausing"})
        self.assertEqual(self.links(), [])
        self.assertEqual(self.cli("reconnect", job["job"])["environment"], job["environment"])
        self.cli("collect", job["job"])
        self.assertEqual(self.cli("close", job["job"])["result"], "deleted")
        self.assertEqual(self.links(), [])

    def test_tailscale_problems_stop_before_a_fork(self):
        self.use_tailscale(mode=0o644)
        self.assertIn("0600", self.cli("start", "@scratch", "-", "codex", code=1))
        self.use_tailscale()
        (self.root / "other-tailnet").touch()
        self.assertIn("another tailnet", self.cli("start", "@scratch", "-", "codex", code=1))
        self.assertEqual(self.calls("fork"), [])

    def test_environment_with_secrets_is_refused(self):
        for values, message in (({"passSecrets": True}, "--secrets false"),
                                ({"passSandboxCredentials": True}, "--boat-credentials false"),
                                ({"passSecrets": None}, "--secrets false"), ({"repos": ["a/b"]}, "repositories")):
            self.environments(**values)
            self.assertIn(message, self.cli("start", "@scratch", "-", "codex", code=1))
        (self.root / "environments.json").write_text("[]")
        self.assertIn("does not exist", self.cli("start", "@scratch", "-", "codex", code=1))
        self.assertEqual(self.calls("fork"), [])

    def test_same_provider_twice_and_pool_limit(self):
        jobs = self.cli("start", "@scratch", "-", "codex", "codex")["jobs"]
        self.assertEqual(len({j["environment"] for j in jobs}), 2)
        self.assertIn("at most 10", self.cli("start", "@scratch", "-", *["codex"] * 9, code=1))
        self.assertEqual(len(self.calls("fork")), 2)

    def test_antigravity_is_enabled(self):
        job = self.cli("start", "@scratch", "-", "antigravity")["jobs"][0]
        settings = json.loads((self.root / job["sandbox"] / ".t3/userdata/settings.json").read_text())
        self.assertTrue(settings["providerInstances"]["antigravity"]["enabled"])

    def test_service(self):
        program = "launchctl" if sys.platform == "darwin" else "systemctl"
        path = Path(self.cli("service", "install")["service"])
        self.assertTrue(path.is_relative_to(self.home))
        text = "".join(p.read_text() for p in path.parent.iterdir())
        self.assertIn(str(BINARY), text)
        self.assertIn(str(HERE / "bin"), text)
        if sys.platform == "darwin":
            import plistlib
            self.assertEqual(plistlib.loads(path.read_bytes())["ProgramArguments"], [str(BINARY), "sweep"])
        self.assertTrue(self.calls(program))
        self.env["BOAT_POOL_PROGRAM"] = "/opt/wrapper"
        self.cli("service", "install")
        self.assertIn("/opt/wrapper", "".join(p.read_text() for p in path.parent.iterdir()))
        self.cli("service", "remove")
        self.assertEqual(list(path.parent.iterdir()), [])

    def test_corrupt_patch_is_not_stored(self):
        job = self.scratch()
        Path(job["checkout"], "a").write_text("a\n")
        (self.root / "corrupt").touch()
        self.assertIn("SHA-256", self.cli("collect", job["job"], code=1))
        self.assertEqual(list(self.jobs_dir().rglob("*.patch")), [])

    def test_missing_sandbox_is_cleaned_up_locally(self):
        job = self.scratch()
        (self.root / job["sandbox"] / "box.json").unlink()
        self.assertEqual(self.cli("close", job["job"])["result"], "already gone")
        self.assertEqual((self.links(), self.calls("delete")), ([], []))

    def test_limits_and_arguments_fail_closed(self):
        for limits in ({}, {"canStart": False, "subscriptionRemainingSeconds": 1e6}, {"canStart": True},
                       {"canStart": True, "subscriptionRemainingSeconds": 7199},
                       {"canStart": True, "subscriptionRemainingSeconds": 1e6,
                        "starts": {"minute": {"remaining": 0}}}):
            self.limits(**limits)
            self.cli("start", "@scratch", "-", "codex", code=1)
        self.limits(canStart=True, subscriptionRemainingSeconds=1e6)
        for bad in (("@scratch", "a" * 40, "codex"), ("a/b", "main", "codex"), ("a/..", "a" * 40, "codex"),
                    ("@scratch", "-", *["codex"] * 11), ("@scratch", "-", "other")):
            self.cli("start", *bad, code=1)
        self.assertEqual(self.calls("fork"), [])

    def test_config_is_private_and_keeps_its_pool(self):
        path = self.home / ".config/boat-pool/config.json"
        self.assertEqual((path.stat().st_mode & 0o777, path.parent.stat().st_mode & 0o777), (0o600, 0o700))
        pool = json.loads(path.read_text())["pool"]
        self.cli("init", "--template", "bx_two", "--environment", "work", code=1)
        self.assertEqual(self.cli("init", "--template", "bx_two", "--environment", "work", "--force")["pool"], pool)


if __name__ == "__main__":
    unittest.main()
