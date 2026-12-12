"""Live, local integration checks. Only positive Dev cases touch data objects."""

import io
import stat
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access
import preserve


def reject(call, exception):
    try:
        call()
    except exception:
        return
    raise AssertionError("Negative probe passed")


def main():
    root = access.ROOT
    release = root / "releases" / access.VERSION
    entries = preserve.frozen(release / "split.json")
    for bad in (
        "../escape",
        "/absolute",
        "C:/test",
        "dir\\file",
        "x:stream",
        "aux.pdf",
        "x /data",
    ):
        reject(lambda bad=bad: preserve.check_name(zipfile.ZipInfo(bad)), ValueError)
    link = zipfile.ZipInfo("link")
    link.external_attr = stat.S_IFLNK << 16
    reject(lambda: preserve.check_name(link), ValueError)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr("x", "bytes")
    reject(
        lambda: list(
            preserve.scan(
                io.BytesIO(stream.getvalue().replace(b"bytes", b"other")), [2, 500]
            )
        ),
        zipfile.BadZipFile,
    )
    reject(lambda: access.Corpus("ADMIN"), PermissionError)
    for role in access.ROLES:
        c = access.Corpus(role)
        n = c.verify()
        denied = set(entries) - set(c.ids())
        if not all(
            r["set"] == "dev" and r["input_type"] == "vce"
            for h, r in entries.items()
            if h in c.ids()
        ):
            raise AssertionError
        with patch.object(
            Path, "read_bytes", side_effect=AssertionError("Opened a blocked object")
        ):
            for h in [*denied, "../", "0" * 64, "", c.ids()[0][:12]]:
                reject(lambda h=h, c=c: c.read(h), PermissionError)
        with patch.object(Path, "read_bytes", return_value=b"tampered"):
            reject(lambda c=c: c.read(c.ids()[0]), ValueError)
            reject(lambda role=role: access.Corpus(role), ValueError)
        print(role, len(c.ids()), n, "blocked before opening", len(denied))
    a = access.Corpus("ATHENA")
    b = access.Corpus("NEXUS")
    t = access.Corpus("TITAN")
    if not set(b.ids()) < set(a.ids()) < set(t.ids()):
        raise AssertionError
    h = b.ids()[0]
    if not (b.read(h) == a.read(h) == t.read(h) and b.read(h).startswith(b"%PDF")):
        raise AssertionError
    ledger = (
        root
        / "ledger"
        / "v2"
        / "d7190edc0269c38b0a243528366b401b522263830c962f646ce410afc9b84b6e"
    )
    rows = preserve.verify_inventory(ledger)
    if any(
        h in t.ids()
        for h in {
            r["sha"]
            for r in rows
            if r["match"] != "dev" or r["role"] in ("answer_or_teacher", "report")
        }
    ):
        raise AssertionError
    print("Cross-role byte parity, quarantine, integrity and archive probes OK")


if __name__ == "__main__":
    main()
