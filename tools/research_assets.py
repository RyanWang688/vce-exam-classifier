"""Research-asset register, content-addressed backup vault and restore drill (OPERATION TITAN ATLAS III P1).

Why: on 2026-12-09 a disk clean-up deleted every folder in vce-bank whose name was not on a keep list. That took
the frozen 61-question audit, the 196-item defect ledger, base85 and the nested test paper with it. Nothing said those
folders were evidence. This tool makes that explicit:

  register   record what an asset is (class, protection, backup policy). Writes <bank>/.assets.json, which
             snapshot_housekeeping.py prune reads: only classes temp_output / regenerable_cache may ever be pruned.
  backup     copy every asset whose policy is "vault" into a content-addressed vault (objects/ab/<sha256>) plus a
             mirror, and append a manifest entry per file (path, sha256, size, class, provenance status).
  verify     re-hash every vault object (and the mirror), then restore all entries of the latest manifest into a
             scratch folder and compare hashes (restore drill). Also checks the shared _assets image store: every
             file name must equal the SHA-256 of its content; unreferenced files are reported, never deleted.
  status     print the register and the latest backup per asset.

Nothing here deletes research data. The only removal is the scratch folder the restore drill creates itself.
Sealed sets (val / holdout / blind_*) are never read: their identity comes from the SHA-256 recorded in the split file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

BANK = Path(os.environ.get("VCE_BANK_ROOT", r"D:\workshop\vce-bank"))
VAULT = Path(os.environ.get("VCE_VAULT", r"D:\workshop\vce-research-vault"))
MIRROR = Path(os.environ.get("VCE_VAULT_MIRROR", str(Path.home() / "vce-research-vault-mirror")))

# class -> (protection, backup policy)
CLASSES = {
    "raw_corpus": ("never_delete", "split_sha_only"),       # original papers; identity = SHA-256 in the split file; never copied off this machine
    "sealed_corpus": ("never_read", "split_sha_only"),      # val / holdout / blind: identity from the split file only
    "frozen_baseline": ("never_delete", "vault"),
    "review_evidence": ("never_delete", "vault"),           # page checks, screenshots, verdicts
    "research_ledger": ("never_delete", "vault"),
    "recovered_evidence": ("never_delete", "vault"),        # reconstructed / partially recovered copies (ATLAS III P0)
    "regenerable_cache": ("delete_with_authorisation", "none"),
    "temp_output": ("delete_with_authorisation", "none"),
    "git_worktree": ("owner_only", "none"),                 # other engines' worktrees: never touched by this project
    "shared_images": ("orphans_report_only", "integrity_check"),
}
STATUSES = {"ORIGINAL", "VERIFIED_RECOVERED", "PARTIAL_RECOVERY", "RECONSTRUCTED", "MISSING", "UNVERIFIABLE"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def reg_path() -> Path:
    return VAULT / "register.json"


def load_register() -> dict:
    p = reg_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"version": 1, "assets": {}}


def save_register(reg: dict) -> None:
    VAULT.mkdir(parents=True, exist_ok=True)
    tmp = reg_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, reg_path())
    # the bank-level view that snapshot_housekeeping.py reads
    bank = {}
    for name, a in reg["assets"].items():
        p = Path(a["path"])
        if p.parent == BANK or p == BANK / "_assets":
            bank[p.name] = {"class": a["class"], **({"orphan_delete": False} if a["class"] == "shared_images" else {})}
    if BANK.exists():
        f = BANK / ".assets.json"
        f.write_text(json.dumps({"generated_by": "tools/research_assets.py", "assets": bank}, indent=1), encoding="utf-8")


def files_of(a: dict) -> list[Path]:
    p = Path(a["path"])
    if p.is_file():
        return [p]
    pats = a.get("include") or ["**/*"]
    out = []
    for pat in pats:
        out += [f for f in p.glob(pat) if f.is_file()]
    exc = a.get("exclude") or []
    return sorted({f for f in out if not any(f.match(e) for e in exc)})


def cmd_register(args) -> int:
    if args.cls not in CLASSES:
        print(f"unknown class {args.cls}; one of {sorted(CLASSES)}")
        return 2
    if args.status and args.status not in STATUSES:
        print(f"unknown status {args.status}; one of {sorted(STATUSES)}")
        return 2
    reg = load_register()
    prot, policy = CLASSES[args.cls]
    reg["assets"][args.name] = {
        "path": str(Path(args.path)), "class": args.cls, "protection": prot, "backup": policy,
        "include": args.include or None, "exclude": args.exclude or None,
        "status": args.status or "ORIGINAL", "provenance": args.note or "", "depends_on": args.depends or [],
        "registered": now(),
    }
    save_register(reg)
    print(f"registered {args.name}: {args.cls} ({prot}, backup {policy})")
    return 0


def put_object(root: Path, src: Path, digest: str) -> Path:
    dst = root / "objects" / digest[:2] / digest
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        shutil.copyfile(src, tmp)
        if sha256(tmp) != digest:
            tmp.unlink()
            raise RuntimeError(f"copy of {src} does not hash to {digest}")
        os.replace(tmp, dst)
    return dst


def cmd_backup(args) -> int:
    reg = load_register()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    manifest = {"created": now(), "vault": str(VAULT), "mirror": str(MIRROR), "entries": []}
    for name, a in sorted(reg["assets"].items()):
        if args.only and name not in args.only:
            continue
        if a["backup"] == "vault":
            fs = files_of(a)
            if not fs:
                print(f"  {name}: MISSING (no files at {a['path']})")
                manifest["entries"].append({"asset": name, "missing": True})
                continue
            for f in fs:
                d = sha256(f)
                put_object(VAULT, f, d)
                if not args.no_mirror:
                    put_object(MIRROR, f, d)
                manifest["entries"].append({"asset": name, "class": a["class"], "status": a["status"],
                                            "path": str(f), "rel": f.relative_to(a["path"]).as_posix() if f != Path(a["path"]) else f.name,
                                            "sha256": d, "size": f.stat().st_size})
            print(f"  {name}: {len(fs)} files")
        elif a["backup"] == "hash_manifest":
            fs = files_of(a)
            manifest["entries"] += [{"asset": name, "class": a["class"], "status": a["status"], "path": str(f),
                                     "sha256": sha256(f), "size": f.stat().st_size, "hash_only": True} for f in fs]
            print(f"  {name}: {len(fs)} files hashed (not copied)")
    out = VAULT / "manifests" / f"{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.no_mirror:
        (MIRROR / "manifests").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, MIRROR / "manifests" / out.name)
        shutil.copyfile(reg_path(), MIRROR / "register.json")
    n = sum(1 for e in manifest["entries"] if "sha256" in e)
    print(f"manifest {out} ({n} files)")
    return 0


def latest_manifest(root: Path) -> Path | None:
    ms = sorted((root / "manifests").glob("*.json"))
    return ms[-1] if ms else None


def check_assets_store(bank: Path) -> dict:
    d = bank / "_assets"
    bad, total, size = [], 0, 0
    names = set()
    if d.is_dir():
        for f in d.rglob("*"):
            if not f.is_file() or f.suffix == ".tmp":
                continue
            total += 1
            size += f.stat().st_size
            names.add(f.relative_to(d).as_posix().lower())
            if f.stem.lower() != sha256(f):
                bad.append(str(f))
    refs = set()
    for s in bank.iterdir() if bank.is_dir() else []:
        man = s / "_assets.manifest"
        if s.is_dir() and man.exists():
            for line in man.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    refs.add(line.split("\t")[-1].replace("\\", "/").split("_assets/")[-1].lower())
    return {"files": total, "bytes": size, "hash_mismatch": bad, "unreferenced": len(names - refs),
            "dangling_refs": sorted(refs - names)[:20], "dangling_count": len(refs - names)}


def cmd_verify(args) -> int:
    ok = True
    for root in [VAULT] + ([] if args.no_mirror else [MIRROR]):
        objs = list((root / "objects").rglob("*")) if (root / "objects").exists() else []
        objs = [o for o in objs if o.is_file()]
        bad = [o for o in objs if sha256(o) != o.name]
        print(f"{root}: {len(objs)} objects, {len(bad)} corrupt")
        ok &= not bad
    m = latest_manifest(VAULT)
    if m:
        man = json.loads(m.read_text(encoding="utf-8"))
        es = [e for e in man["entries"] if "sha256" in e and not e.get("hash_only")]
        scratch = Path(tempfile.mkdtemp(prefix="vault-restore-drill-"))
        try:
            fails = 0
            for i, e in enumerate(es):
                src = VAULT / "objects" / e["sha256"][:2] / e["sha256"]
                dst = scratch / e["asset"] / e["rel"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not src.exists():
                    fails += 1
                    continue
                shutil.copyfile(src, dst)
                fails += sha256(dst) != e["sha256"]
            print(f"restore drill from {m.name}: {len(es) - fails}/{len(es)} files restored with matching SHA-256")
            ok &= fails == 0
        finally:
            shutil.rmtree(scratch, ignore_errors=True)  # only the drill's own scratch folder
        live = [e for e in man["entries"] if "sha256" in e]
        changed = [e["path"] for e in live if Path(e["path"]).exists() and e["status"] == "ORIGINAL"
                   and e["class"] in ("frozen_baseline", "research_ledger") and sha256(Path(e["path"])) != e["sha256"]]
        gone = [e["path"] for e in live if not Path(e["path"]).exists()]
        print(f"live copies: {len(gone)} missing from their original path, {len(changed)} frozen files changed")
        for p in gone[:10]:
            print("  missing:", p)
        for p in changed[:10]:
            print("  CHANGED:", p)
        ok &= not changed
    s = check_assets_store(BANK)
    print(f"_assets: {s['files']} files {s['bytes'] / 2 ** 30:.2f} GB, {len(s['hash_mismatch'])} name/content mismatches, "
          f"{s['unreferenced']} unreferenced (reported only), {s['dangling_count']} referenced but missing")
    ok &= not s["hash_mismatch"]
    print("VERIFY", "OK" if ok else "FAILED")
    return 0 if ok else 1


def cmd_status(args) -> int:
    reg = load_register()
    for name, a in sorted(reg["assets"].items()):
        print(f"{name:<34} {a['class']:<19} {a['protection']:<26} {a['status']:<18} {a['path']}")
    m = latest_manifest(VAULT)
    print("latest manifest:", m or "none")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("name"); r.add_argument("path"); r.add_argument("cls")
    r.add_argument("--status"); r.add_argument("--note"); r.add_argument("--include", nargs="*")
    r.add_argument("--exclude", nargs="*"); r.add_argument("--depends", nargs="*")
    b = sub.add_parser("backup"); b.add_argument("--only", nargs="*"); b.add_argument("--no-mirror", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("--no-mirror", action="store_true")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return {"register": cmd_register, "backup": cmd_backup, "verify": cmd_verify, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
