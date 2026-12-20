"""Evidence accounting after independent predictions have been frozen."""

from engines import ARCH, digest, require, service
from exchange import migrate
from press import put


def credit(row, proof):
    if not row["proved"] or not proof or proof.get("status") != "verified":
        return 0
    if (
        row["comparison"] == "MATCH"
        and row["id"] == proof["question_id"]
        and row["marks"] == proof["marks"] == 1
    ):
        return 1
    # Constructed responses require complete proof and rubric adjudication.
    return 0


def numeric_credit(row, part, family, checks):
    # Single accuracy criterion only. Never infer a method mark from a number.
    import re
    from fractions import Fraction

    if (
        not row["proved"]
        or row["marks"] != 1
        or family not in ("claim", "distribution")
        or not part["id"].endswith("a")
    ):
        return 0
    if checks["status"] != "SUBCLAIMS_CHECKED" or not checks["tasks"]:
        return 0
    if family == "distribution" and "expected" not in part["prompt"]:
        return 0
    if "litres" in part["prompt"] + part["criteria"][0] and row["units"] not in (
        "litres per minute",
        "L/min",
    ):
        return 0
    gold = re.search(r"(?:=|\$)(-?\d+(?:/\d+)?)\$", part["criteria"][0])
    answer = re.sub(r"\\(?:d)?frac\{(-?\d+)\}\{(\d+)\}", r"\1/\2", row["exact"].strip())
    if not gold or not re.fullmatch(r"-?\d{1,10}(?:/[1-9]\d{0,9})?", answer):
        return 0
    return int(
        Fraction(gold[1])
        == Fraction(answer)
        == Fraction(checks["tasks"][0]["proof"]["computed"])
    )


def extend(root, edition, report, requests, records):
    inputs = [p["input_sha256"] for p in records]
    require(len(inputs) == len(set(inputs)) == len(requests), "duplicate identity")
    edges = {}
    for n in (1, 2):
        packet = migrate(edition, report, n)
        for q in packet.exam.questions:
            edges.update(q.dependencies.prerequisites)
    evidence = {
        k: digest(r["visual_evidence"]) for k, r in requests.items() if r["has_figure"]
    }
    calibration = edition["figures"]["B1"].get("program")
    if calibration and calibration["graph"]["role"] == "essential":
        points = requests["B5"]["visual_evidence"]["points"]
        require(
            len(points) >= 150
            and all(
                abs(float(y) - calibration["b"] - calibration["m"] * float(x)) < 0.001
                for x, y in points
            ),
            "wrong calibration graph",
        )
    work = {
        "binding": digest(edition),
        "questions": edition["questions"],
        "figures": edition["figures"],
        "graphs": evidence,
        "edges": edges,
    }
    written = service("written", work, ARCH)
    require(
        sum(p["marks"] for p in written) == 100
        and [p["id"] for p in written]
        == [p["id"] for q in work["questions"] for p in q["parts"]],
        "written ledger",
    )
    report["written"] = written
    by_id = {p["id"]: p for p in written}
    mc = {p["question_id"]: p for p in report["archimedes"]["proofs"]}
    require(
        report["binding"] == work["binding"] == report["archimedes"]["edition"],
        "binding drift",
    )
    mapping = {
        p["id"]: (p, q["family"]) for q in edition["questions"] for p in q["parts"]
    }
    for p in report["parts"]:
        pid = p["id"].replace(".", "")
        p["credit"] = (
            numeric_credit(p, *mapping[pid], by_id[pid])
            if pid in mapping
            else credit(p, mc.get(pid))
        )
        p["author_status"] = by_id[pid]["status"] if pid in by_id else mc[pid]["status"]
        if p["author_status"] == "CONFLICT":
            p["comparison"] = "CONFLICT"
    report["verified_marks"] = sum(p["credit"] for p in report["parts"])
    report["needs_review"] = 120 - report["verified_marks"]
    report["solver_inputs"] = inputs
    put(root / "written.json", written)
