"""Compare frozen dev occurrences to IV-C and write an ID-only local upstream handoff."""

import hashlib
import json
import runpy
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from mie.data import DatasetSplit
from mie.math_semantic import attribute_formula_outcome, build_formula_evidence_record, parse_to_canonical_ir

BASELINE = "cf4dd28b9b6412d409f051194874fac678af35af"


def baseline_flags(batch, root):
    """Run the historical parser in its own interpreter to isolate module state."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "baseline.zip"
        subprocess.run(["git", "archive", "-o", str(archive), BASELINE, "engine/src"], cwd=root, check=True)
        with zipfile.ZipFile(archive) as source:
            source.extractall(tmp)
        program = (
            "import sys,json\nsys.path.insert(0,sys.argv[1])\n"
            "from mie.math_semantic import parse_to_canonical_ir\n"
            "for line in sys.stdin: print(int(parse_to_canonical_ir(json.loads(line)).parse_ok))"
        )
        result = subprocess.run([sys.executable, "-I", "-c", program, str(Path(tmp) / "engine/src")],
                                input="".join(json.dumps(tex) + "\n" for _, _, tex in batch),
                                text=True, capture_output=True, check=True)
    flags = [int(line) for line in result.stdout.splitlines()]
    if len(flags) != 5600 or sum(flags) != 3682:
        raise ValueError("Historical dev population or baseline changed")
    return flags


def main():
    root = Path(__file__).resolve().parents[2]
    digest = hashlib.sha256()
    for p in sorted((root / "engine/src/mie").rglob("*.py")) + [Path(__file__).resolve()]:
        digest.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes())
    version = digest.hexdigest()
    suite = runpy.run_path(str(Path(__file__).with_name("bench_phase4c_reasoning_and_retrieval.py")))
    target = suite["CHECKPOINT_DIR"].with_name("phase4d_checkpoints") / version
    target.mkdir(parents=True, exist_ok=True)
    summary_path = target / "first_fault_summary.json"
    if summary_path.exists():
        print(summary_path.read_text())
        return
    batch, _, _ = suite["_frozen_5600_dev_formulas"](suite["_load_frozen_dev_records"]())
    transitions, faults = Counter(), Counter()
    rows = []
    for (record, formula, tex), previous in zip(batch, baseline_flags(batch, root), strict=True):
        rid = record["record_id"]
        ir = parse_to_canonical_ir(tex, provenance=rid)
        transitions[f"{previous}->{int(ir.parse_ok)}"] += 1
        if ir.parse_ok:
            continue
        flags = formula.get("flags") or []
        fr, _ = build_formula_evidence_record(
            formula_id=formula.get("formula_id") or rid + "#f", record_id=rid, document_id=record["document"]["sha256"],
            split_set=DatasetSplit.DEV, latex_extracted=formula.get("latex_extracted") or tex,
            latex_normalized=tex, renders_syntax_ok=bool(formula.get("renders", True)),
            upstream_flags=flags, source_fidelity_status="not_verified", parse_ir=True, precomputed_ir=ir,
        )
        attribution = attribute_formula_outcome(formula_rec=fr, question_flags=record["quality"].get("flags") or [],
                                               formula_flags=flags, diagnostic=ir.diagnostic)
        if attribution is None:
            raise ValueError("Unattributed dev parse failure")
        category = attribution.primary_category.value
        if not previous:
            faults[category] += 1
        rows.append(dict(record_id=rid, formula_id=fr.formula_id, document_sha256=fr.document_id,
                         pages=record["question"].get("pages", []), previously_parsed=bool(previous),
                         category=category, certainty=attribution.attribution_certainty.value,
                         owner=attribution.responsible_engine.value, first_fault_stage=attribution.first_fault_stage,
                         requested_evidence=("dev glyph runs or OMML with original source region" if category[0] in "ABG"
                                             else "dev scope and binding comparison against the IR")))
    (target / "first_fault_dev.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    result = json.dumps(dict(baseline=BASELINE, source_hash=version, transitions=transitions, still_failing=faults), indent=2)
    summary_path.write_text(result, encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
