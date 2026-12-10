"""Tests for tools/research_assets.py: register -> backup -> verify/restore drill, and the bank-level view prune reads."""
import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


class ResearchAssetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ra-test-"))
        os.environ["VCE_BANK_ROOT"] = str(self.tmp / "bank")
        os.environ["VCE_VAULT"] = str(self.tmp / "vault")
        os.environ["VCE_VAULT_MIRROR"] = str(self.tmp / "mirror")
        import research_assets
        self.ra = importlib.reload(research_assets)
        (self.tmp / "bank" / "base1").mkdir(parents=True)
        (self.tmp / "bank" / "base1" / "a.bank.json").write_text('{"q": 1}', encoding="utf-8")
        (self.tmp / "ledger").mkdir()
        (self.tmp / "ledger" / "l.json").write_text("[1, 2]", encoding="utf-8")

    def tearDown(self):
        for k in ("VCE_BANK_ROOT", "VCE_VAULT", "VCE_VAULT_MIRROR"):
            os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cmd(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = self.ra.main(list(argv))
        return rc, out.getvalue()

    def test_register_backup_verify(self):
        self.assertEqual(self.run_cmd("register", "base1", str(self.tmp / "bank" / "base1"), "frozen_baseline")[0], 0)
        self.assertEqual(self.run_cmd("register", "ledger", str(self.tmp / "ledger"), "research_ledger")[0], 0)
        view = json.loads((self.tmp / "bank" / ".assets.json").read_text(encoding="utf-8"))["assets"]
        self.assertEqual(view["base1"]["class"], "frozen_baseline")
        self.assertEqual(self.run_cmd("backup")[0], 0)
        rc, out = self.run_cmd("verify")
        self.assertEqual(rc, 0, out)
        self.assertIn("2/2 files restored", out)
        # a frozen file that changes afterwards is flagged
        (self.tmp / "bank" / "base1" / "a.bank.json").write_text('{"q": 2}', encoding="utf-8")
        rc, out = self.run_cmd("verify")
        self.assertEqual(rc, 1)
        self.assertIn("CHANGED", out)

    def test_corrupt_object_detected(self):
        self.run_cmd("register", "ledger", str(self.tmp / "ledger"), "research_ledger")
        self.run_cmd("backup")
        obj = next(p for p in (self.tmp / "vault" / "objects").rglob("*") if p.is_file())
        obj.write_bytes(b"tampered")
        rc, out = self.run_cmd("verify")
        self.assertEqual(rc, 1)
        self.assertIn("1 corrupt", out)

    def test_unknown_class_rejected(self):
        self.assertEqual(self.run_cmd("register", "x", str(self.tmp), "whatever")[0], 2)


if __name__ == "__main__":
    unittest.main()
