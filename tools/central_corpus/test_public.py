"""Portable regression on synthetic data only. No shared storage required."""

import io
import stat
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from access import checked
from preserve import check_name, kind, scan, sha


def archive(name, data):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(name, data)
    return f.getvalue()


class Intake(unittest.TestCase):
    def test_zip(self):
        source = archive("x.zip", archive("data.pdf", b"synthetic"))
        entries = list(scan(io.BytesIO(source), [2, 2048]))
        self.assertEqual(entries[-1], (("x.zip", "data.pdf"), b"synthetic"))
        for limits in ([1, 2048], [2, 1]):
            with self.assertRaises(ValueError):
                list(scan(io.BytesIO(source), limits))
        with self.assertRaises(zipfile.BadZipFile):
            list(
                scan(io.BytesIO(source.replace(b"synthetic", b"something")), [2, 2048])
            )

    def test_paths(self):
        for name in ("../file", "/abs", "C:/temp", "NUL.ext", "abc:alternate", "A\\B"):
            with self.assertRaises(ValueError):
                check_name(zipfile.ZipInfo(name))
        z = zipfile.ZipInfo("x")
        z.external_attr = stat.S_IFLNK << 16
        with self.assertRaises(ValueError):
            check_name(z)

    def test_screening(self):
        for suffix in (
            "Solns",
            "Answers",
            "Teachers",
            "Marking guide",
            "Examiner report",
        ):
            self.assertIn(
                kind("Trial Exam 1_" + suffix + ".pdf"), {"report", "answer_or_teacher"}
            )
        self.assertEqual(kind("__MACOSX/._file.pdf"), "metadata")

    def test_checksum(self):
        with (
            patch.object(Path, "read_bytes", return_value=b"synthetic"),
            self.assertRaises(ValueError),
        ):
            checked(Path(__file__).resolve(), sha(b"different"))


if __name__ == "__main__":
    unittest.main()
