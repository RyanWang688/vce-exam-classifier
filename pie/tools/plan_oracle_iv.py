"""Publish a composed request or evaluate the sealed Examiner demand set."""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.examiner_author import Edition
from vce_pie.oracle.examiner_pdf import check, publish
from vce_pie.oracle.examiner_planner import Demand, construct, from_text
from vce_pie.oracle.modelling import Unresolved


def planned_edition(demand):
    q = construct(demand)
    return Edition(
        "Planned research question",
        0,
        20,
        ("Show working for written responses.",),
        ((demand.mode, (q,)),),
    )


def evaluate(commitment, private, revision, out):
    metadata = json.loads(commitment.read_bytes())
    raw = private.read_bytes()
    if hashlib.sha256(raw).hexdigest() != metadata["sha256"]:
        raise ValueError(
            "The private requests differ from the pre-implementation commitment."
        )
    rows = json.loads(raw)
    count = Counter(d["mode"] for d in rows)
    if len(rows) != metadata["rows"] or count != metadata["per_form"]:
        raise ValueError("The frozen request denominators differ.")
    started = perf_counter()
    observed = []
    forms = defaultdict(Counter)
    signatures = set()
    with TemporaryDirectory(prefix="athena-planner-eval-") as tmp:
        for row in rows:
            mode = row["mode"]
            request = Demand(**{k: v for k, v in row.items() if k != "id"})
            forms[mode]["requests"] += 1
            evidence = {"id": row["id"], "mode": mode, "family": row["family"]}
            try:
                edition = planned_edition(request)
            except Unresolved as exc:
                forms[mode]["abstained"] += 1
                evidence.update(status="UNKNOWN", reason=str(exc))
            else:
                forms[mode]["generated"] += 1
                try:
                    path = Path(tmp) / "unseen-student.pdf"
                    publish(edition, path)
                    checks = check(edition, path)
                except (Unresolved, ValueError, AssertionError, ArithmeticError) as exc:
                    forms[mode]["failed"] += 1
                    evidence.update(status="FAILED", reason=str(exc))
                else:
                    forms[mode]["verified"] += 1
                    q = edition.items()[0]
                    signature = (
                        q.intent.content[0],
                        bool(q.model.figure),
                        tuple((p.target, p.uses) for p in q.assessment.parts),
                    )
                    signatures.add(signature)
                    evidence.update(status="VERIFIED", checked_parts=checks)
            observed.append(evidence)
    report = {
        "evaluated_revision": revision,
        "requests_sha256": metadata["sha256"],
        "forms": forms,
        "distinct_verified_structures": len(signatures),
        "cases": observed,
        "seconds": round(perf_counter() - started, 3),
        "paid_calls": 0,
    }
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        json.dumps(
            {k: v for k, v in report.items() if k != "cases"},
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("publish")
    one.add_argument("request")
    one.add_argument("output", type=Path)
    holdout = sub.add_parser("evaluate")
    for name in ("commitment", "private", "out"):
        holdout.add_argument(name, type=Path)
    holdout.add_argument("--revision", required=True)
    args = parser.parse_args()
    if args.command == "evaluate":
        evaluate(args.commitment, args.private, args.revision, args.out)
    else:
        edition = planned_edition(from_text(args.request))
        args.output.mkdir(parents=True, exist_ok=True)
        student = args.output / "oracle-iv-planned-example-student.pdf"
        publish(edition, student)
        verified = check(edition, student)
        publish(
            edition, args.output / "oracle-iv-planned-example-teacher.pdf", teacher=True
        )
        print(json.dumps({"verified_parts": verified, "marks": edition.marks}))


if __name__ == "__main__":
    main()
