"""Behaviour without hub configuration must stay as it was."""
import unittest

from base import Base, Machine


class Local(Base):
    def test_full_cycle(self):
        m = Machine(self.root, "solo")
        self.assertIn("#1 queued for api", m.q("add", "api", "do it").stdout)
        self.assertEqual(m.sent(), ["api"])
        m.q("answer", "1", "done")
        m.q("validate", "1", "checked")
        out = m.q("show", "1").stdout
        self.assertIn("#1 api [validated]", out)
        self.assertIn("checked", out)
        self.assertRegex(m.q("list", "--all").stdout, r"^#1\s+validated\s+api\s+\d\d-\d\d")

    def test_one_task_per_agent(self):
        m = Machine(self.root, "solo")
        m.q("add", "api", "one")
        m.q("add", "api", "two")
        self.assertEqual(m.sent(), ["api"])

    def test_retry_and_cancel(self):
        m = Machine(self.root, "solo")
        m.q("add", "api", "one")
        m.q("answer", "1", "bad")
        self.assertIn("#2 re-queued", m.q("reject", "1", "no", "--retry").stdout)
        m.q("cancel", "2")
        self.assertIn("cancelled", m.q("show", "2").stdout)


if __name__ == "__main__":
    unittest.main()
