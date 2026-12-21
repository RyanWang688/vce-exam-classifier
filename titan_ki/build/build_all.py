"""Rebuild every titan-ki data artefact and write data/MANIFEST.json.

usage (paths are local inputs, never stored in the outputs):
  python -I -B titan_ki/build/build_all.py --sd <Study Design docx> --catalog <TITAN catalog json>
         --bank <parse bank dir> --reports <report dir with manifest.tsv>
"""

import argparse
import csv
import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import DATA, sha256_file  # noqa: E402

FILES = ["curriculum_graph.json", "papers.json", "questions.json", "similarity_index.json", "difficulty_evidence.json",
         "misconception_evidence.json", "blueprint_priors.json", "misconception_patterns.json", "visual_priors.json",
         "marking_patterns.json", "curriculum_profile.json", "dependency_reference.json"]


def run(script, *args):
    subprocess.check_call([sys.executable, "-I", "-B", "-X", "utf8", str(HERE / script), *args])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sd", required=True)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--bank", required=True)
    ap.add_argument("--reports", required=True)
    ap.add_argument("--excerpts")
    a = ap.parse_args()
    run("curriculum.py", "--sd", a.sd)
    run("corpus.py", "--catalog", a.catalog, "--bank", a.bank)
    run("reports.py", "--reports", a.reports, *(["--excerpts", a.excerpts] if a.excerpts else []))
    run("knowledge.py")
    run("dep_reference.py")
    files = {f: {"sha256": sha256_file(DATA / f), "bytes": (DATA / f).stat().st_size} for f in FILES}
    reports = [r for r in csv.DictReader(open(Path(a.reports) / "manifest.tsv", encoding="utf8"), delimiter="\t")]
    cat = json.load(open(a.catalog, encoding="utf8"))
    qm = json.load(open(DATA / "questions.json", encoding="utf8"))["manifest"]
    code = {p.name: sha256_file(p) for p in sorted(list(HERE.glob("*.py")) + [HERE.parent / "service.py", HERE.parent / "tei.py"])}
    data_version = "tki-" + hashlib.sha256(json.dumps({k: v["sha256"] for k, v in files.items()}, sort_keys=True).encode()).hexdigest()[:16]
    manifest = {
        "schema": "titan-ki/manifest/v1", "data_version": data_version, "data_class": "real_derived",
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {
            "study_design": {"sha256": sha256_file(a.sd), "document": "VCE Mathematics Study Design 2023-2027"},
            "cc1": {"release": cat["version"], "role": cat["role"], "catalog_entries": len(cat["catalog"])},
            "parse_bank": qm["bank"],
            "reports": [{k: r[k] for k in ("subject", "year", "exam", "sitting", "url", "sha256", "status")} for r in reports],
            "rules": qm["rules"],
        },
        "generator": {"code_sha256": code},
        "files": files,
        "content_policy": "derived structure and statistics only; no protected question text, figures, answers, marking guides or report wording",
    }
    (DATA / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(data_version)


if __name__ == "__main__":
    main()
