"""Replay two ATHENA-authored papers through fixed exporter and real MIE. No CC1."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from mie.data import (
    DatasetSplit,
    SQLiteQuestionRepository,
    apply_contract_v12_events,
    ingest_claude_bank_export,
)
from vce_pie.oracle.lineage import Dependencies

PIN = "8728113afb3d95c6273ef3c46a8380ba3f540e8a"
ROOT = Path(__file__).resolve().parents[2]
PAPERS = (
    "98bab153b2d51da1042ccbbe38f6b14756bfdbdc156abbe56d03d2b8fe1b3ff3",
    "2735e0eb115799019d0b81a94524b54cbf2356a46cf03daee1170e73ba8ecb0d",
)


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f)
    return path


def run(banks, architect=False):
    pin, documents, directory = (
        (
            "b1e98fe59432bd58dba5eeb45d33742c68f44d91",
            [
                "d5530e4be9cf7721ac117eb05a96531a7609574b0e473b3d1228f54156f419b0",
                "df6c4dfe21f6b71922045e247a796a84da8df0d8bd26471bec0155fc9c00488f",
            ],
            "output/pdf/architect-release/level/student",
        )
        if architect
        else (PIN, PAPERS, "output/pdf/virtuoso-press/student")
    )
    if architect in ("olympus", "apex"):
        documents = ["9a4f249f1f9b8e898bb7f55e4f5d48463682df1dde5a865675eb0441b76478b6","9aaf0b7e07b216b4c01dbd25a954c4430ddf94663b6ed4e40ca5990a3e29bfe9"]
        directory = "output/pdf/olympus-press/student"
    if architect == "apex":
        pin = "686c526f12c13af8123de0dcdd4771548d603469"
    if architect == "apex" or (banks / "_run.json").exists():
        manifest = json.loads((banks / "_run.json").read_bytes())
        if manifest != {"served_commit": pin, "inputs": list(documents), "run_id": banks.name}:
            raise ValueError("parser provenance mismatch")
    if os.environ.get("ATHENA_STRICT_MIE") != "1":
        raise RuntimeError("use verify.py")
    from mie.data import claude_contract

    actual = Path(claude_contract.__file__).resolve()
    if not actual.is_relative_to(Path(os.environ["ATHENA_MIE_SOURCE"]).resolve()):
        raise RuntimeError("MIE import drift")
    work = Path(tempfile.mkdtemp(prefix="methods-audit-"))
    print(work)

    def tool(name, *args):
        path = work / "snapshot" / "tools" / "corpus" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(
                subprocess.check_output(
                    ["git", "show", pin + ":tools/corpus/" + name], cwd=ROOT
                )
            )
        return json.loads(
            subprocess.check_output([sys.executable, "-I", str(path), *args])
        )

    split = write(
        work / "synthetic.json",
        {
            "papers": [
                {"sha": s, "set": "dev", "input_type": "synthetic"} for s in documents
            ]
        },
    )
    for j, s in enumerate(documents, 1):
        filename = f"exam-{j}.pdf"
        if hashlib.sha256((ROOT / directory / filename).read_bytes()).hexdigest() != s:
            raise ValueError("edition drift")
        name = s[:12] + ".bank.json"
        bank = json.loads((banks / name).read_bytes())
        bank["paper"].update(file_name=filename, file_type="pdf")
        write(work / name, bank)

    def export(base, target):
        stats = tool(
            "export_contract.py",
            "--set",
            "dev",
            "--minor",
            "2",
            "--commit",
            pin,
            "--split",
            split,
            "--results",
            base,
            "--out",
            target,
        )
        print(stats)
        return [json.loads(l) for l in target.read_bytes().splitlines()]

    records = export(work, work / "a.jsonl")
    repo = SQLiteQuestionRepository(str(work / "dev.db"))
    report, _, qs = ingest_claude_bank_export(records, repo=repo, parse_formula_ir=True)
    formulas = [f for q in qs for f in q.formula_records]
    print(
        {
            "questions": len(qs),
            "occurrences": len(formulas),
            "semantic": sum(bool(f.semantic_parse_ok) for f in formulas),
            "retrievable": report.retrievable_count,
            "ids": len({f.occurrence_id for f in formulas}),
        }
    )
    if (
        report.retrievable_count
        or len(formulas) != len({f.occurrence_id for f in formulas})
        or len(formulas) != sum(len(r["formulas"]) for r in records)
    ):
        raise ValueError("unsafe admission or occurrence loss")
    for f in formulas:
        if not f.semantic_parse_ok:
            print("parse abstention", f.occurrence_id)
    # Controlled corruption in a separate parser snapshot, never a correction of the real book.
    scratch = work / "fault"
    scratch.mkdir()
    for j, s in enumerate(documents):
        name = s[:12] + ".bank.json"
        bank = json.loads((work / name).read_bytes())
        if not j:
            q = bank["questions"][1]
            q["text"] = q["text"].replace("+14", "+15")
            bank["questions"][0]["sub_parts"][0]["text"] = "Missing formula"
        write(scratch / name, bank)
    export(scratch, work / "b.jsonl")
    print(
        tool(
            "contract_events.py",
            work / "a.jsonl",
            work / "b.jsonl",
            "--out",
            work / "delta.jsonl",
        )
    )
    events = [json.loads(l) for l in (work / "delta.jsonl").read_bytes().splitlines()]
    deps = Dependencies(records)
    for s in documents:
        deps.bind(
            "proof:" + s,
            {r["record_id"] for r in records if r["document"]["sha256"] == s},
        )
        deps.bind("edition:" + s, {"proof:" + s})
    deps.bind("bundle", {"edition:" + s for s in documents})
    deps.apply(events)
    result = apply_contract_v12_events(
        events, repo=repo, target_splits=(DatasetSplit.DEV,)
    )
    print(result.model_dump(), len(deps.stale))
    if (
        len(qs) != 33
        or (result.corrected_count, result.withdrawn_count) != (3, 2)
        or result.events_applied != len(events)
        or "bundle" not in deps.stale
        or "edition:" + documents[1] in deps.stale
    ):
        raise ValueError("incomplete replay")
    for ev in events:
        q = repo.get_question(ev["record_id"], tenant_id="shared_vcaa")
        if q.admitted_for_generation or not any(
            f.occurrence_id == ev["occurrence_id"] and (f.evidence_stale or f.revoked)
            for f in q.formula_records
        ):
            raise ValueError("unsafe state")
    print("Persistent replay checked. No admission.")


if __name__ == "__main__":
    mode = sys.argv[2:]
    run(Path(sys.argv[1]), mode[0] if mode in (["olympus"], ["apex"]) else mode == ["architect"])
