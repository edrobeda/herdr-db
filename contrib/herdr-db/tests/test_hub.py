"""Two machines sharing one queue."""
import json
import sqlite3
import subprocess
import unittest

from base import BIN, Base, Machine


class Hub(Base):
    def two(self):
        return Machine(self.root, "g15", self.hub), Machine(self.root, "asus", self.hub)

    def test_each_machine_sends_only_its_own(self):
        a, b = self.two()
        b.agents({"api": "working", "site": "idle"})
        b.q("add", "api", "from asus")
        a.q("tick")
        self.assertEqual(a.sent(), [])
        a.q("add", "api", "from g15")
        self.assertEqual(a.sent(), ["api"])
        b.agents({"api": "idle"})
        b.q("tick")
        self.assertEqual(b.sent(), ["api"])

    def test_single_history_and_list(self):
        a, b = self.two()
        a.q("add", "api", "from g15")
        b.q("add", "site", "from asus")
        out = a.q("list").stdout
        self.assertRegex(out, r"#1\s+g15\s+sent\s+api")
        self.assertRegex(out, r"#2\s+asus\s+sent\s+site")
        self.assertNotIn("asus", a.q("list", "--mine").stdout)
        self.assertFalse(a.db.exists())

    def test_warns_about_other_machine(self):
        a, b = self.two()
        a.q("add", "api", "touching the api")
        out = b.q("add", "api", "me too").out
        self.assertIn("g15", out)
        self.assertIn("#1", out)
        self.assertIn("#2 queued for api", out)

    def test_old_answers_do_not_warn(self):
        a, b = self.two()
        a.q("add", "api", "old")
        a.q("answer", "1", "done")
        self.assertIn("g15", b.q("add", "api", "soon after").out)
        b.q("cancel", "2")
        with sqlite3.connect(self.hub / "demo.db") as c:
            c.execute("UPDATE tasks SET answered_at=datetime('now','-3 days') WHERE id=1")
        self.assertNotIn("g15", b.q("add", "api", "days later").out)

    def test_retry_belongs_to_the_machine_that_rejects(self):
        a, b = self.two()
        a.q("add", "api", "one")
        a.q("answer", "1", "bad")
        b.q("reject", "1", "fix it", "--retry")
        self.assertEqual(b.sent(), ["api"])
        self.assertRegex(a.q("list").stdout, r"#2\s+asus\s+sent")

    def test_wait_without_ids_only_own_tasks(self):
        a, b = self.two()
        a.q("add", "api", "one")
        self.assertIn("nothing open", b.q("wait").stdout)

    def test_git_state_recorded(self):
        a, _ = self.two()
        repo = self.root / "repo"
        repo.mkdir()
        for cmd in (["init", "-q", "-b", "work"],
                    ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(repo), *cmd], check=True)
        (repo / "new.txt").write_text("x")
        a.q("add", "api", "one")
        a.q("answer", "1", "done", cwd=repo)
        self.assertRegex(a.q("show", "1").stdout, r"git: work [0-9a-f]{7,}, 1 uncommitted, no upstream")

    def test_no_git_folder(self):
        a, _ = self.two()
        a.q("add", "api", "one")
        a.q("answer", "1", "done")
        self.assertNotIn("git:", a.q("show", "1").stdout)

    def test_two_claims_send_once(self):
        a, _ = self.two()
        a.agents({"api": "working"})
        a.q("add", "api", "one")

        def claim():
            p = subprocess.run(["python3", str(BIN / "q-hub"), str(self.hub)], capture_output=True, text=True,
                               input=json.dumps({"ws": "demo", "op": "claim", "args": {"tid": 1}}), check=True)
            return json.loads(p.stdout)["result"]

        self.assertEqual([claim(), claim()], [True, False])

    def test_list_is_light_but_dispatch_gets_full_prompt(self):
        a, _ = self.two()
        a.agents({"api": "working"})
        long = "word " * 500
        a.q("add", "api", long)

        def call(op, **args):
            p = subprocess.run(["python3", str(BIN / "q-hub"), str(self.hub)], capture_output=True, text=True,
                               input=json.dumps({"ws": "demo", "op": op, "args": args}), check=True)
            return json.loads(p.stdout)["result"]

        row = call("list_tasks", everything=True)[0]
        self.assertNotIn("response", row)
        self.assertLessEqual(len(row["prompt"]), 300)
        self.assertEqual(call("queue_state", machine="g15")["pending"][0]["prompt"].strip(), long.strip())

    def test_hub_refuses_unknown_operation_and_workspace(self):
        for req in ({"ws": "demo", "op": "sql", "args": {}}, {"ws": "../x", "op": "list_tasks", "args": {}}):
            p = subprocess.run(["python3", str(BIN / "q-hub"), str(self.hub)], input=json.dumps(req),
                               capture_output=True, text=True)
            self.assertFalse(json.loads(p.stdout)["ok"], req)

    def test_unreachable_hub(self):
        m = Machine(self.root, "g15", self.hub, hub_cmd="false")
        p = m.q("list", ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("hub", p.stderr)
        self.assertFalse(m.db.exists())

    def test_answer_is_saved_when_hub_is_down(self):
        m = Machine(self.root, "g15", self.hub, hub_cmd="false")
        p = m.q("answer", "7", "precious text", ok=False)
        saved = list((m.dir / ".herdr-db-unsent").glob("*7*"))
        self.assertEqual(len(saved), 1, p.out)
        self.assertEqual(saved[0].read_text(), "precious text")
        self.assertIn(str(saved[0]), p.stderr)


class Import(Base):
    def old_db(self, name, texts):
        m = Machine(self.root, name)
        m.agents({"api": "working"})
        for t in texts:
            m.q("add", "api", t)
        m.q("answer", "1", "x")
        m.q("reject", "1", "again", "--retry")
        for tid in range(2, len(texts) + 2):
            m.q("cancel", str(tid))
        return m.db

    def imp(self, *args):
        return subprocess.run(["python3", str(BIN / "q-import"), str(self.hub / "demo.db"), *map(str, args)],
                              capture_output=True, text=True)

    def test_import_both_twice(self):
        g15, asus = self.old_db("old_g15", ["a", "b"]), self.old_db("old_asus", ["c"])
        for _ in range(2):
            for args in (("g15", g15, "--keep-ids"), ("asus", asus)):
                p = self.imp(*args)
                self.assertEqual(p.returncode, 0, p.stderr)
        with sqlite3.connect(self.hub / "demo.db") as c:
            rows = c.execute("SELECT id, machine, origin_id, parent_id, prompt FROM tasks ORDER BY id").fetchall()
        self.assertEqual([r[:4] for r in rows],
                         [(1, "g15", 1, None), (2, "g15", 2, None), (3, "g15", 3, 1),
                          (4, "asus", 1, None), (5, "asus", 2, 4)])
        a = Machine(self.root, "g15", self.hub)
        self.assertIn("#5 api", a.q("show", "asus:2").stdout)

    def test_refuses_open_tasks(self):
        m = Machine(self.root, "busy")
        m.q("add", "api", "running")
        p = self.imp("g15", m.db)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("pending or sent", p.stderr)


if __name__ == "__main__":
    unittest.main()
