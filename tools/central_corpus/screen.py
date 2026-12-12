"""Additional fail-closed checks on pre-authorised Methods student PDFs only."""

import hashlib
import json
import re
import sys
from pathlib import Path

import pymupdf as pdf


def screen(root):
    release = root / "releases" / "cc1-d7190edc0269-40731c7fc171"
    seal = (release / "seal.json").read_bytes()
    if (
        hashlib.sha256(seal).hexdigest()
        != "5fd47c89e22211c7d663e2a36c9caf692a872fc3cb4228160b3e16465f74ea0e"
    ):
        raise ValueError("Unexpected seal")
    raw = (release / "grants.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != json.loads(seal)["files"]["grants.json"]:
        raise ValueError("Unexpected grants")
    accepted = []
    total = 0
    pages = 0
    for h, v in json.loads(raw).items():
        if "NEXUS" not in v:
            continue
        total += 1
        b = (root / "objects" / h[:2] / h).read_bytes()
        if hashlib.sha256(b).hexdigest() != h:
            raise ValueError("Changed student PDF")
        with pdf.open(stream=b, filetype="pdf") as d:
            pages += len(d)
            if d.needs_pass or d.embfile_count() or any(p.first_annot for p in d):
                continue
            txt = "\n".join(p.get_text() for p in d)
            if len(txt) < len(d) * 60 or not re.search(
                r"(?i)mathematical\s+methods", txt
            ):
                continue
            if re.search(
                r"(?i)examination report|assessor.s report|suggested (solutions|answers)|worked solutions|marking (scheme|guide)|sample response|correct answer\s*[:=]",
                txt,
            ):
                continue
            accepted.append(h)
    result = ("\n".join(sorted(accepted)) + "\n").encode("ascii")
    print(total, pages, len(accepted), hashlib.sha256(result).hexdigest())
    return result


if __name__ == "__main__":
    root = Path(sys.argv[1])
    result = screen(root)
    target = root / "releases" / "cc1-d7190edc0269-40731c7fc171" / "student.sha256"
    if target.exists():
        if target.read_bytes() != result:
            raise ValueError("Student list drift")
    else:
        with target.open("xb") as f:
            f.write(result)
        target.chmod(0o444)
