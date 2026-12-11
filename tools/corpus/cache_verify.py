"""P8 shared-cache integrity and rebuildability check (read only: never deletes, renames or rewrites a cache file).

    python -I -X utf8 tools/corpus/cache_verify.py integrity --assets <_assets dir> --ocr <ocr-cache dir>
                                                   [--snapshots <bank root>] --out <report.json>
    python -I -X utf8 tools/corpus/cache_verify.py rebuild --ocr <shared ocr-cache> --cold <fresh ocr-cache>
                                                   --warm-run <dir> --cold-run <dir> --out <report.json>

integrity
  _assets   every file is named by its own sha256: rehash all of them; flag leftovers (*.tmp) and names that are not
            <2 hex>/<64 hex>.<ext>; every `_assets.manifest` line in the snapshot folders must point at a file that exists.
  ocr-cache every entry is <2 hex>/<64 hex>.json under the folder of its first two hex digits, parses as JSON and has
            the shape the page reads (text: str, lines: list of lines with words / bbox). The key is a hash chain
            computed by the page (image pixels + earlier images + stage + engine), so it cannot be recomputed from the
            entry: that is what `rebuild` checks.
rebuild
  The same frozen code is run twice on the same papers: once against the shared cache (warm), once against an empty
  cache folder (cold: every OCR call is recomputed by Tesseract and written there). Then
   * every cold entry whose key also exists in the shared cache must be byte-identical to it (rebuildable);
   * a cold key missing from the shared cache is reported (the shared cache never saw that chain);
   * the question output of the warm and cold runs must be identical (the cache does not change results).
The report holds counts and key prefixes only (OCR text is exam text and stays outside the repository).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

KEY = re.compile(r"^[0-9a-f]{64}$")


def integrity(a) -> dict:
    out = {}
    assets = Path(a.assets)
    c, bad, size = collections.Counter(), [], 0
    for f in assets.rglob("*"):
        if not f.is_file():
            continue
        size += f.stat().st_size
        if f.name.endswith(".tmp"):
            c["tmp_leftover"] += 1
            continue
        stem = f.name.split(".")[0]
        if not KEY.match(stem) or f.parent.name != stem[:2]:
            c["bad_name"] += 1
            bad.append(f.relative_to(assets).as_posix()[:80])
            continue
        if hashlib.sha256(f.read_bytes()).hexdigest() == stem:
            c["hash_ok"] += 1
        else:
            c["hash_mismatch"] += 1
            bad.append(f.relative_to(assets).as_posix())
    out["assets"] = {"dir": assets.name, "files": sum(c.values()), "bytes": size, **c, "examples": bad[:10]}
    if a.snapshots:
        m = collections.Counter()
        for man in Path(a.snapshots).glob("*/_assets.manifest"):
            m["manifests"] += 1
            for line in man.read_text(encoding="utf-8").splitlines():
                parts = line.split("\t")
                if len(parts) != 2:
                    continue
                m["lines"] += 1
                m["target_exists" if (assets / parts[1]).exists() else "target_missing"] += 1
        out["asset_manifests"] = dict(m)
    ocr = Path(a.ocr)
    o, ex = collections.Counter(), []
    for f in ocr.rglob("*"):
        if not f.is_file():
            continue
        if f.name.endswith(".tmp"):
            o["tmp_leftover"] += 1
            continue
        stem = f.name[:-5] if f.name.endswith(".json") else ""
        if not KEY.match(stem) or f.parent.name != stem[:2]:
            o["bad_name"] += 1
            ex.append(f.name[:20])
            continue
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            o["invalid_json"] += 1
            ex.append(stem[:12])
            continue
        lines = j.get("lines")
        shape = isinstance(j.get("text"), str) and isinstance(lines, list) and all(
            isinstance(l, dict) and isinstance(l.get("words", []), list) and isinstance(l.get("bbox", {}), dict) for l in lines)
        o["shape_ok" if shape else "bad_shape"] += 1
        o["empty_text"] += not (j.get("text") or "").strip()
    out["ocr_cache"] = {"dir": ocr.name, "files": sum(v for k, v in o.items() if k != "empty_text"), **o, "examples": ex[:10]}
    out["ok"] = not (c["hash_mismatch"] or c["bad_name"] or o["invalid_json"] or o["bad_shape"] or o["bad_name"]
                     or out.get("asset_manifests", {}).get("target_missing"))
    return out


def bank_texts(run: Path) -> dict:
    res = {}
    for f in sorted(run.glob("*.bank.json")):
        qs = json.loads(f.read_text(encoding="utf-8")).get("questions") or []
        res[f.name] = [(q.get("section"), q.get("question_number"), q.get("text"),
                        [(p.get("label"), p.get("text")) for p in q.get("sub_parts") or []]) for q in qs]
    return res


def rebuild(a) -> dict:
    shared, cold = Path(a.ocr), Path(a.cold)
    c = collections.Counter()
    differ = []
    for f in cold.rglob("*.json"):
        c["cold_entries"] += 1
        s = shared / f.parent.name / f.name
        if not s.exists():
            c["not_in_shared"] += 1
        elif s.read_bytes() == f.read_bytes():
            c["identical"] += 1
        else:
            c["differs"] += 1
            differ.append(f.name[:12])
    coldrun = bank_texts(Path(a.cold_run))
    warm = {k: v for k, v in bank_texts(Path(a.warm_run)).items() if k in coldrun}  # warm run may hold more papers
    same = sum(1 for k in warm if coldrun.get(k) == warm[k])
    out = {"entries": dict(c), "differ_key_prefixes": differ[:20],
           "outputs": {"warm_papers": len(warm), "cold_papers": len(coldrun), "identical_papers": same,
                       "differing_papers": sorted(k[:12] for k in warm if coldrun.get(k) != warm[k])},
           }
    out["ok"] = c["differs"] == 0 and same == len(warm) == len(coldrun) and c["cold_entries"] > 0
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["integrity", "rebuild"])
    ap.add_argument("--assets")
    ap.add_argument("--ocr")
    ap.add_argument("--snapshots")
    ap.add_argument("--cold")
    ap.add_argument("--warm-run")
    ap.add_argument("--cold-run")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rep = integrity(a) if a.mode == "integrity" else rebuild(a)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
