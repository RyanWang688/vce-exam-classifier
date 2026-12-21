"""Join archive hashes to historical metadata. No evaluation source is opened."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preserve import (
    DOC,
    SPLIT,
    digest,
    frozen,
    kind,
    put,
    record,
    sha,
    verify_inventory,
)


def groups(rows, key):
    return dict(sorted(Counter(str(r[key]) for r in rows).items()))


def identity(r):
    if not (r["year"].isdigit() and r["publisher"] != "?"):
        return None
    m = re.search(r"(?i)(?:exam(?:ination)?|paper)[ _-]*([12])\b", Path(r["path"]).stem)
    if not m:
        return None
    subject = next(
        (
            k
            for k, p in (
                ("mm", r"method|\bmm\b"),
                ("sm", r"specialist|\bsm\b"),
                ("gm", r"general|further"),
            )
            if re.search(p, r["path"], re.IGNORECASE)
        ),
        None,
    )
    if subject:
        return r["publisher"], r["year"], subject, m[1]
    return None


def run(args):
    index = frozen(args.split)
    root = args.root
    if not re.fullmatch("[a-f0-9]{64}", args.archive):
        raise ValueError("Archive ID")
    ledger = root / "ledger" / "v2" / args.archive
    rows = verify_inventory(ledger)
    if digest(root / "archives" / (args.archive + ".zip")) != args.archive:
        raise ValueError("Archive mismatch")
    release = root / "releases" / ("cc1-" + args.archive[:12] + "-" + SPLIT[:12])
    docs = [r for r in rows if r["ext"] in DOC and r["role"] != "metadata"]
    byhash = defaultdict(list)
    names = defaultdict(set)
    families = defaultdict(set)
    for r in docs:
        byhash[r["sha"]].append(r)
        names[Path(r["path"]).name.casefold()].add(r["sha"])
        if r["role"] == "paper_candidate" and identity(r):
            families[identity(r)].add(r["sha"])
    unique = list({r["sha"]: r for r in docs}.values())
    raw = args.fixtures / "corpus"
    old = {
        p.relative_to(raw).as_posix(): p.stat().st_size
        for p in raw.rglob("*")
        if p.is_file()
    }
    intake = {
        r["path"].removeprefix("Exam Training/"): r["size"]
        for r in rows
        if r["origin"] == "zip" and r["path"].startswith("Exam Training/")
    }
    history = {}
    for file in args.split.parent.glob("split-*.json"):
        ids = {r["sha"] for r in json.loads(file.read_bytes())["papers"]}
        history[file.name] = [digest(file), len(ids), len(ids - index.keys())]
    collector = json.loads(args.collector.read_bytes())
    known = {r["sha256"] for r in collector}
    status = Counter()
    eligibility = {}
    inventory = []
    for h, r in sorted(index.items()):
        src = args.fixtures / r["base"] / r["rel"]
        exists = src.is_file()
        entry = {
            "sha": h,
            "base": r["base"],
            "set": r["set"],
            "exists": exists,
            "in_zip": h in byhash,
        }
        inventory.append(entry)
        if not exists:
            status["missing_path"] += 1
        if r["set"] != "dev":
            status["sealed_metadata_only"] += 1
            continue
        if exists and digest(src) == h:
            status["dev_exact"] += 1
            if h not in byhash:
                b = src.read_bytes()
                if sha(b) != h:
                    raise ValueError("Dev source changed")
                put(root / "objects" / h[:2] / h, b)
        else:
            status["dev_missing_or_changed"] += 1
            if h not in byhash:
                continue
        if r["input_type"] != "vce":
            status[r["input_type"]] += 1
            continue
        if kind(r["rel"]) in ("answer_or_teacher", "ancillary", "report") or any(
            x["role"] != "paper_candidate" or x["check"] == "review"
            for x in byhash.get(h, ())
        ):
            status["ambiguous_alias_or_format"] += 1
            continue
        if "samp" in r["rel"].lower():
            status["sample_review"] += 1
            continue
        if r["format"] not in ("pdf", "docx"):
            continue
        roles = ["TITAN"]
        if (
            r["base"] == "newcorpus"
            and r["publisher"] == "vcaa"
            and r["subject_hint"] == "Mathematical Methods"
            and r["exam"] in ("1", "2")
            and r["format"] == "pdf"
            and re.fullmatch(r"vcaa/20\d\d[-\w]+\.pdf", r["rel"])
        ):
            roles.extend(["ATHENA", "NEXUS"])
        eligibility[h] = roles
    outside = [r for r in unique if r["sha"] not in index]
    conflicts = {k: sorted(s) for k, s in names.items() if len(s) > 1}
    versions = [{"key": k, "ids": sorted(v)} for k, v in families.items() if len(v) > 1]
    record(
        release / "review.json",
        {"same_name": conflicts, "possible_versions": versions, "history": inventory},
    )
    put(release / "split.json", args.split.read_bytes())
    record(release / "grants.json", eligibility)
    recheck = set(byhash) - {h for h, r in index.items() if r["set"] != "dev"}
    recheck.update(h for h, r in index.items() if r["set"] == "dev")
    stored = 0
    for h in recheck:
        path = root / "objects" / h[:2] / h
        if digest(path) != h:
            raise ValueError("Object hash mismatch")
        stored += path.stat().st_size
    stats = {
        "archive": args.archive,
        "split": SPLIT,
        "history": history,
        "collector": {
            "sha": digest(args.collector),
            "count": len(collector),
            "in_split": len(known & index.keys()),
            "in_archive": len(known & set(byhash)),
            "unaccounted_new_batch": len(
                {r["sha256"] for r in collector if r["dedupe_status"] == "unique"}
                - index.keys()
            ),
        },
        "physical": {
            "original_files": len(old),
            "zip_root_files": len(intake),
            "missing_original": len(intake.keys() - old.keys()),
            "extra_original": len(old.keys() - intake.keys()),
            "different_size": sum(
                old[k] != intake[k] for k in old.keys() & intake.keys()
            ),
        },
        "status": status,
        "stored": stored,
        "objects": len(recheck),
        "archive_records": groups(rows, "origin"),
        "archive_expanded": sum(r["size"] for r in rows if r["origin"] == "zip"),
        "nested_expanded": sum(r["size"] for r in rows if r["origin"] == "nested"),
        "roles": groups(rows, "role"),
        "formats": groups(docs, "ext"),
        "checks": groups(docs, "check"),
        "publishers": groups(docs, "publisher"),
        "years": groups(docs, "year"),
        "matched": groups(unique, "match"),
        "outside_roles": groups(outside, "role"),
        "distinct": len(unique),
        "duplicates": len(docs) - len(unique),
        "duplicate_groups": sum(len(v) > 1 for v in byhash.values() if v),
        "same_name": len(conflicts),
        "possible_versions": len(versions),
        "linked": Counter(role for roles in eligibility.values() for role in roles),
    }
    record(release / "stats.json", stats)
    record(
        release / "seal.json",
        {
            "version": release.name,
            "archive": args.archive,
            "split": SPLIT,
            "ledger": digest(ledger / "complete.json"),
            "files": {
                f: digest(release / f)
                for f in ("split.json", "review.json", "stats.json", "grants.json")
            },
        },
    )
    print(json.dumps(stats, indent=1))
    print("SEAL", digest(release / "seal.json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "fixtures", "split", "collector"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--archive", required=True)
    run(p.parse_args())
