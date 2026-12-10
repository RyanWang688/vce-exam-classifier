"""Tests for tools/snapshot_housekeeping.py — run: python -m unittest tests/test_snapshot_housekeeping.py

Every test builds a fake bank in a temp folder (VCE_HOUSEKEEPING_ALLOW_ROOT points the delete guard there)
and a local bare git repository as the data repository's remote, so nothing touches D:\\workshop\\vce-bank or GitHub.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import snapshot_housekeeping as hk  # noqa: E402

OLD = time.time() - 10 * 3600


def make_snapshot(root: Path, name: str, when: float, questions: dict, review: int = 0, age: float = OLD, assets=()):
    d = root / name
    d.mkdir()
    for key, qs in questions.items():
        bank = {"paper": {"paper_title": key}, "questions": [{"source_id": sid, "question_number": sid, "text": text} for sid, text in qs.items()],
                "assets": [{"id": f"{a}#s", "file": f"../_assets/{a}"} for a in assets]}
        (d / f"{key}.bank.json").write_text(json.dumps(bank), encoding="utf-8")
        (d / f"{key}.result.json").write_text(json.dumps({"rel": f"{key}.pdf", "n": len(qs), "review": review, "error": ""}), encoding="utf-8")
    run = {"date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when)), "served_commit": "abc" + name, "integrity": "ok"}
    (d / "_run.json").write_text(json.dumps(run), encoding="utf-8")
    os.utime(d / "_run.json", (age, age))
    os.utime(d, (age, age))
    return d


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hk-test-"))
        self.root = self.tmp / "bank"
        self.root.mkdir()
        os.environ["VCE_HOUSEKEEPING_ALLOW_ROOT"] = str(self.root)

    def tearDown(self):
        os.environ.pop("VCE_HOUSEKEEPING_ALLOW_ROOT", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def snaps(self, n, **kw):
        for i in range(n):
            make_snapshot(self.root, f"base{100 + i}", OLD + i * 60, {"k1": {"q1": f"text {i}"}}, **kw)

    def publish_all(self, cls="temp_output", orphan_delete=True):
        names = [p.name for p in self.root.iterdir() if p.is_dir() and not p.name.startswith("_")]
        (self.root / ".published").write_text("\n".join(names), encoding="utf-8")
        reg = {n: {"class": cls} for n in names}
        reg["_assets"] = {"class": "shared_images", "orphan_delete": orphan_delete}
        (self.root / ".assets.json").write_text(json.dumps({"assets": reg}), encoding="utf-8")

    def test_unregistered_or_protected_never_deleted(self):
        self.snaps(5)
        self.publish_all(cls="frozen_baseline", orphan_delete=False)
        a = self.root / "_assets" / "ab"
        a.mkdir(parents=True)
        (a / "old.jpg").write_bytes(b"x")
        os.utime(a / "old.jpg", (OLD, OLD))
        r = quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(r["delete"], [])
        self.assertEqual(len(self.remaining()), 5)
        self.assertTrue((a / "old.jpg").exists())
        (self.root / ".assets.json").unlink()
        r = quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(r["delete"], [])
        self.assertIn("unregistered", " ".join(r["kept"].values()))

    def remaining(self):
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and not p.name.startswith("_"))

    def data_repo(self, remote_ok=True):
        git = hk.find_git()
        remote = self.tmp / "remote.git"
        subprocess.run([git, "init", "-q", "--bare", str(remote)], check=True)
        repo = self.tmp / "data"
        subprocess.run([git, "init", "-q", str(repo)], check=True)
        for k, v in (("user.name", "test"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false")):
            subprocess.run([git, "-C", str(repo), "config", k, v], check=True)
        subprocess.run([git, "-C", str(repo), "remote", "add", "origin", str(remote if remote_ok else self.tmp / "missing.git")], check=True)
        subprocess.run([git, "-C", str(repo), "checkout", "-q", "-b", "main"], check=True)
        subprocess.run([git, "-C", str(repo), "config", "push.default", "current"], check=True)
        return repo


class PruneTests(Base):
    def test_deletion_freeze_blocks_apply(self):
        self.snaps(5)
        self.publish_all()
        a = self.root / "_assets" / "ab"
        a.mkdir(parents=True)
        (a / "old.jpg").write_bytes(b"x")
        os.utime(a / "old.jpg", (OLD, OLD))
        (self.root / ".deletion-frozen").write_text("frozen", encoding="utf-8")
        r = quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertFalse(r["applied"])
        self.assertEqual(len(self.remaining()), 5)
        self.assertTrue((a / "old.jpg").exists())

    def test_keeps_newest_n(self):
        self.snaps(6)
        self.publish_all()
        quiet(hk.do_prune, self.root, 3, apply=True)
        self.assertEqual(self.remaining(), ["base103", "base104", "base105"])

    def test_keep_count_is_configurable(self):
        self.snaps(4)
        self.publish_all()
        (self.root / ".housekeeping.json").write_text(json.dumps({"keep_latest": 1, "prune_apply": True}), encoding="utf-8")
        quiet(hk.main, ["prune", "--bank-root", str(self.root)])
        self.assertEqual(self.remaining(), ["base103"])

    def test_dry_run_deletes_nothing(self):
        self.snaps(5)
        self.publish_all()
        r = quiet(hk.do_prune, self.root, 2, apply=False)
        self.assertEqual(r["delete"], ["base100", "base101", "base102"])
        self.assertEqual(len(self.remaining()), 5)
        quiet(hk.main, ["prune", "--bank-root", str(self.root), "--keep", "2"])  # default is a dry run too
        self.assertEqual(len(self.remaining()), 5)

    def test_pinned_never_deleted(self):
        self.snaps(5)
        self.publish_all()
        (self.root / ".keep").write_text("# pinned\nbase100\n", encoding="utf-8")
        quiet(hk.do_prune, self.root, 2, apply=True)
        self.assertEqual(self.remaining(), ["base100", "base103", "base104"])

    def test_unpublished_never_deleted(self):
        self.snaps(5)
        (self.root / ".published").write_text("base100\nbase102\n", encoding="utf-8")
        (self.root / ".assets.json").write_text(json.dumps({"assets": {f"base{100 + i}": {"class": "temp_output"} for i in range(5)}}), encoding="utf-8")
        quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(self.remaining(), ["base101", "base103", "base104"])

    def test_recent_or_running_never_deleted(self):
        self.snaps(3)
        make_snapshot(self.root, "base090", OLD - 3600, {"k1": {"q1": "x"}}, age=time.time() - 600)  # touched 10 min ago
        make_snapshot(self.root, "base091", OLD - 7200, {"k1": {"q1": "x"}})
        (self.root / "base091" / "_run.lock").write_text("{}", encoding="utf-8")
        os.utime(self.root / "base091" / "_run.lock", (OLD, OLD))
        self.publish_all()
        quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(self.remaining(), ["base090", "base091", "base102"])

    def test_only_bank_root_is_pruned(self):
        os.environ.pop("VCE_HOUSEKEEPING_ALLOW_ROOT")
        self.snaps(4)
        self.publish_all()
        with self.assertRaises(hk.HousekeepingError):
            quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(len(self.remaining()), 4)
        self.assertEqual(quiet(hk.main, ["run", "--bank-root", str(self.root)]), 1)

    def test_unreferenced_assets_removed(self):
        a = self.root / "_assets" / "ab"
        a.mkdir(parents=True)
        for n in ("ab1.jpg", "ab2.jpg", "ab3.jpg"):
            (a / n).write_bytes(b"x")
            os.utime(a / n, (OLD, OLD))
        (a / "ab4.jpg").write_bytes(b"new")  # younger than 2 h: kept even though unreferenced
        make_snapshot(self.root, "base100", OLD, {"k1": {"q1": "a"}}, assets=["ab/ab1.jpg"])
        make_snapshot(self.root, "base101", OLD + 60, {"k1": {"q1": "a"}}, assets=["ab/ab2.jpg"])
        self.publish_all()
        quiet(hk.do_prune, self.root, 1, apply=True)
        self.assertEqual(sorted(p.name for p in a.iterdir()), ["ab2.jpg", "ab4.jpg"])


class PublishTests(Base):
    def test_push_failure_deletes_nothing(self):
        self.snaps(5)
        repo = self.data_repo(remote_ok=False)
        (self.root / ".housekeeping.json").write_text(json.dumps({"prune_apply": True, "keep_latest": 1}), encoding="utf-8")
        rc = quiet(hk.main, ["run", "--bank-root", str(self.root), "--data-repo", str(repo)])
        self.assertEqual(rc, 1)
        self.assertEqual(len(self.remaining()), 5)
        self.assertFalse((self.root / ".published").exists())

    def test_publish_then_prune(self):
        self.snaps(2)
        repo = self.data_repo()
        rc = quiet(hk.main, ["publish", "--backfill", "--bank-root", str(self.root), "--data-repo", str(repo)])
        self.assertEqual(rc, 0)
        self.assertEqual(hk.read_lines(self.root / ".published"), ["base100", "base101"])
        log = subprocess.run([hk.find_git(), "-C", str(repo), "log", "--format=%s"], capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("snapshot base101: +0 -0 ~1 题", log)
        bank = json.loads((repo / "bank" / "k1.bank.json").read_text(encoding="utf-8"))
        self.assertNotIn("text", bank["questions"][0])  # question text is not published by default
        self.assertTrue((repo / "reports" / "base101.md").exists())
        self.assertIn("*.png", (repo / ".gitignore").read_text(encoding="utf-8"))
        (self.root / ".assets.json").write_text(json.dumps({"assets": {f"base{100 + i}": {"class": "temp_output"} for i in range(5)}}), encoding="utf-8")
        rc = quiet(hk.main, ["prune", "--apply", "--keep", "1", "--bank-root", str(self.root)])
        self.assertEqual(self.remaining(), ["base101"])

    def test_large_file_stops_push(self):
        self.snaps(1)
        repo = self.data_repo()
        (repo / "big.json").write_bytes(b"0" * int((hk.MAX_FILE_MB + 1) * 2 ** 20))
        rc = quiet(hk.main, ["publish", "--bank-root", str(self.root), "--data-repo", str(repo)])
        self.assertEqual(rc, 1)
        self.assertFalse((self.root / ".published").exists())

    def test_missing_data_repo_is_reported(self):
        self.snaps(1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = hk.main(["publish", "--bank-root", str(self.root), "--data-repo", str(self.tmp / "nope")])
        self.assertEqual(rc, 1)
        self.assertIn("does not exist", out.getvalue())


class CompareTests(Base):
    def test_added_removed_modified(self):
        make_snapshot(self.root, "base100", OLD, {"k1": {"q1": "a", "q2": "b", "q3": "c"}}, review=2)
        make_snapshot(self.root, "base101", OLD + 60, {"k1": {"q1": "a", "q2": "B", "q4": "d", "q5": "e"}}, review=1)
        cur, prev = hk.find_snapshot(self.root, None)
        r = hk.compare(cur, prev)
        self.assertEqual((r["questions"]["added"], r["questions"]["removed"], r["questions"]["modified"]), (2, 1, 1))
        self.assertEqual(r["metrics"]["previous"]["no_review_rate"], 33.3)
        self.assertEqual(r["metrics"]["current"]["no_review_rate"], 75.0)
        self.assertIn("+2 -1 ~1 题, 免复核率 33.3% → 75.0%", hk.summary_line(r))
        self.assertEqual(r["commit"], "abcbase101")


if __name__ == "__main__":
    unittest.main()
