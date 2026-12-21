import json
import os
import pathlib
import subprocess
import tempfile
import unittest

BIN = pathlib.Path(__file__).resolve().parents[1] / "bin"

FAKE_HERDR = """#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_HERDR"]
if sys.argv[1:3] == ["agent", "list"]:
    agents = json.load(open(d + "/agents.json"))
    print(json.dumps({"result": {"agents": [{"name": n, "agent_status": s} for n, s in agents.items()]}}))
elif sys.argv[1:3] == ["agent", "prompt"]:
    open(d + "/sent.log", "a").write(sys.argv[3] + "\\n")
"""


class Machine:
    """One computer: its own HOME, fake herdr and local database."""

    def __init__(self, root, name, hub_dir=None, hub_cmd=None):
        self.dir = root / name
        (self.dir / "bin").mkdir(parents=True)
        herdr = self.dir / "bin" / "herdr"
        herdr.write_text(FAKE_HERDR)
        herdr.chmod(0o755)
        self.agents({"api": "idle", "site": "idle"})
        self.db = root / "demo" / ".herdr-db" / f"{name}.db"
        self.env = dict(os.environ, HOME=str(self.dir), FAKE_HERDR=str(self.dir),
                        PATH=f"{self.dir / 'bin'}:{os.environ['PATH']}", Q_DB=str(self.db))
        self.env.pop("Q_SELF", None)
        config = self.dir / "hub"
        self.env["HDB_HUB_CONFIG"] = str(config)
        if hub_dir:
            cmd = hub_cmd or " ".join(["python3", str(BIN / "q-hub"), str(hub_dir)])
            config.write_text("\n".join([f"MACHINE={name}", "WORKSPACE=demo", f"HUB_CMD={cmd}"]) + "\n")

    def agents(self, agents):
        (self.dir / "agents.json").write_text(json.dumps(agents))

    def sent(self):
        log = self.dir / "sent.log"
        return log.read_text().split() if log.exists() else []

    def q(self, *args, stdin=None, cwd=None, ok=True):
        p = subprocess.run(["python3", str(BIN / "q"), *args], env=self.env, input=stdin,
                           cwd=cwd or self.dir, capture_output=True, text=True, timeout=60)
        if ok and p.returncode != 0:
            raise AssertionError(f"q {args} -> {p.returncode}\n{p.stdout}{p.stderr}")
        p.out = p.stdout + p.stderr
        return p


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.hub = self.root / "hubdata"
        self.hub.mkdir()
