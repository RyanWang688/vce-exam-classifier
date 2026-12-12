"""Local custodian inventory. No network, no deletion, no path-based extraction."""

import argparse
import hashlib
import io
import json
import re
import stat
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

SPLIT = "40731c7fc1717bee89ad5d9f81d05b3d20e4a29597b6e1aadccb89c8925efc38"
DOC = {".pdf", ".doc", ".docx"}
MAX = 64 * 1024 * 1024
REPORT = (
    r"report|examrep|assessrep|examiner|marking|feedback|(?:^|[-_ ])rep(?:[-_. ]|$)"
)
KEY = r"solu|soln|(?:^|[^a-z])sols?(?:$|[^a-z])|answer|(?:^|[^a-z])ans(?:$|[^a-z])|worked|guide|teacher|suggested|mark[ _-]?scheme|(?:^|[^a-z])key(?:$|[^a-z])|solutions?"
OTHER = r"formula|data ?book|cover|chem|handwriting|homework|revision|worksheet|correction|errat"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def put(p, b):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink() or p.resolve() != p.absolute():
        raise ValueError("Indirect destination")
    if p.exists():
        if digest(p) != sha(b):
            raise ValueError("Conflict - never overwrite")
        return
    with p.open("xb") as f:
        f.write(b)
    if digest(p) != sha(b):
        raise ValueError("Write error")
    p.chmod(stat.S_IREAD)


def record(p, data):
    put(
        p,
        (
            json.dumps(data, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
        ).encode(),
    )


def check_name(info):
    name = info.orig_filename
    if (
        name != info.filename
        or "\\" in name
        or ":" in name
        or name.startswith("/")
        or any(
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", part)
            for part in name.removesuffix("/").split("/")
        )
        or info.flag_bits & 1
        or stat.S_ISLNK(info.external_attr >> 16)
        or info.file_size > MAX
        or info.file_size > 500 * max(1, info.compress_size)
    ):
        raise ValueError("Unsafe archive member")


def scan(source, budget, chain=()):
    if len(chain) > 3:
        raise ValueError("Archive depth")
    with zipfile.ZipFile(source) as archive:
        seen = set()
        for entry in archive.infolist():
            check_name(entry)
            budget[0] -= 1
            budget[1] -= entry.file_size
            if min(budget) < 0:
                raise ValueError("Archive budget")
            key = entry.filename.casefold()
            if key in seen:
                raise ValueError("Colliding archive paths")
            seen.add(key)
            if entry.is_dir():
                continue
            data = archive.read(entry)
            if len(data) != entry.file_size:
                raise ValueError("Truncated member")
            names = (*chain, entry.filename)
            yield names, data
            if entry.filename.lower().endswith(".zip") and not metadata(entry.filename):
                yield from scan(io.BytesIO(data), budget, names)


def metadata(name):
    return "__MACOSX" in name.split("/") or PurePosixPath(name).name.startswith(
        ("._", ".DS_Store")
    )


def kind(rel):
    name = rel.split("!")[-1]
    if metadata(name):
        return "metadata"
    if name.lower().endswith(".zip"):
        return "container"
    if Path(name).suffix.lower() not in DOC:
        return "unknown"
    if re.search(REPORT, name, re.IGNORECASE):
        return "report"
    if re.search(KEY, name, re.IGNORECASE):
        return "answer_or_teacher"
    if re.search(OTHER, name, re.IGNORECASE):
        return "ancillary"
    if re.search(
        r"exam|trial|paper|practice|test|question|sample|assessment|(?:^|[ _-])(?:mm|sm)[12]",
        Path(name).stem,
        re.IGNORECASE,
    ):
        return "paper_candidate"
    return "unknown"


def shape(data, ext):
    if ext == ".pdf":
        return (
            "pdf_envelope"
            if b"%PDF-" in data[:1024] and b"%%EOF" in data[-8192:]
            else "review"
        )
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as doc:
                if sum(x.file_size for x in doc.infolist()) > MAX * 2:
                    return "review"
                return (
                    "docx_crc"
                    if "word/document.xml" in doc.namelist() and not doc.testzip()
                    else "review"
                )
        except (ValueError, RuntimeError, zipfile.BadZipFile):
            return "review"
    if ext == ".doc":
        return (
            "ole_header"
            if data.startswith(bytes.fromhex("d0cf11e0a1b11ae1"))
            else "review"
        )
    return "other"


def publisher(rel, known):
    if known:
        return known["publisher"]
    return next(
        (
            x
            for x in [
                "vcaa",
                "heffernan",
                "kilbaha",
                "insight",
                "tssm",
                "neap",
                "mav",
                "engage",
                "tsfx",
                "iartv",
                "sace",
                "itute",
                "fhs",
                "qat",
                "legac",
                "exampro",
                "elite",
                "girton",
                "triumph",
                "cse",
                "puffy",
                "twm",
                "aea",
                "wantirna",
            ]
            if re.search(r"(?<![a-z])" + x + r"(?![a-z])", rel, re.IGNORECASE)
        ),
        "?",
    )


def classify(rel, b, index):
    h = sha(b)
    ref = index.get(h)
    ext = Path(rel).suffix.lower()
    typ = kind(rel)
    if ref and ref["input_type"] == "non_exam:report":
        typ = "report"
    if ref and typ == "unknown" and ext in DOC:
        typ = "paper_candidate"
    years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", rel)
    return {
        "path": rel,
        "sha": h,
        "size": len(b),
        "ext": ext,
        "role": typ,
        "check": shape(b, ext) if typ != "metadata" else "metadata",
        "year": str(ref["year"])
        if ref and ref.get("year")
        else years[-1]
        if years
        else "?",
        "publisher": publisher(rel, ref),
        "match": ref["set"] if ref else "outside",
    }


def frozen(p):
    raw = p.read_bytes()
    if sha(raw) != SPLIT:
        raise ValueError("Unexpected split")
    return {r["sha"]: r for r in json.loads(raw)["papers"]}


def ingest(args):
    archive = args.archive
    root = args.root
    version = digest(archive)
    index = frozen(args.split)
    out = root / "ledger" / "v2" / version
    if (out / "complete.json").exists():
        verify_inventory(out)
        if args.loose:
            original = {
                i["path"]: i["sha"]
                for i in json.loads((out / "loose.json").read_bytes())
            }
            current = {
                p.relative_to(args.loose).as_posix(): digest(p)
                for p in args.loose.rglob("*")
                if p.is_file()
                and not p.is_symlink()
                and p.resolve().is_relative_to(args.loose.resolve())
            }
            if original != current:
                raise ValueError("Loose input changed. Use a fresh intake version.")
        print("Reused verified intake", version)
        return
    if not (root / ".deletion-frozen").is_file():
        raise ValueError("Missing freeze")
    if args.loose and not args.loose.is_dir():
        raise ValueError("Loose source missing")
    rows = []

    def add(rel, b, origin):
        r = classify(rel, b, index)
        r["origin"] = origin
        h = r["sha"]
        if (
            r["ext"] in DOC
            and r["role"] != "metadata"
            and r["match"] in ("dev", "outside")
        ):
            put(root / "objects" / h[:2] / h, b)
        rows.append(r)

    for path, data in scan(archive, [30000, 4 * 1024**3]):
        add("!".join(path), data, "nested" if len(path) > 1 else "zip")
    top = {r["path"]: r for r in rows if r["origin"] == "zip"}
    loose = []
    if args.loose:
        for p in sorted(args.loose.rglob("*")):
            if not p.is_file():
                continue
            if (
                p.is_symlink()
                or not p.resolve().is_relative_to(args.loose.resolve())
                or p.stat().st_size > MAX
            ):
                raise ValueError("Invalid loose member")
            rel = p.relative_to(args.loose).as_posix()
            h = digest(p)
            match = top.get(rel)
            state = ("same" if match["sha"] == h else "changed") if match else "extra"
            loose.append({"path": rel, "sha": h, "state": state})
            if state != "same":
                b = p.read_bytes()
                if sha(b) != h:
                    raise ValueError("Source changed")
                add(rel, b, "loose")
    if digest(archive) != version:
        raise ValueError("Archive changed")
    record(out / "inventory.json", rows)
    record(out / "loose.json", loose)
    record(
        out / "complete.json",
        {
            "archive": version,
            "split": SPLIT,
            "bytes": archive.stat().st_size,
            "files": {n: digest(out / n) for n in ("inventory.json", "loose.json")},
        },
    )
    print("Inventory", version, len(rows), Counter(x["state"] for x in loose))


def verify_inventory(out):
    c = json.loads((out / "complete.json").read_bytes())
    if c["archive"] != out.name or c["split"] != SPLIT:
        raise ValueError("Version mismatch")
    for name in ("inventory.json", "loose.json"):
        if digest(out / name) != c["files"][name]:
            raise ValueError("Ledger mismatch")
    return json.loads((out / "inventory.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("root", "archive", "split", "loose"):
        parser.add_argument("--" + field, type=Path, required=field != "loose")
    ingest(parser.parse_args())
