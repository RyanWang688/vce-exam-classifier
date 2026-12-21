"""ATHENA external replay for one locked, already exposed development snapshot.

No solver import, service, corpus, retrieval or answer export. Manual judgements
are valid ONLY for the immutable bytes below. Run with isolated Python (-I -B).
"""

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

FROZEN = "ca7b6d9b2a62e432f7404e724474a51d58ce9d29969cfca2e2b9797731ee3b0e"
REVIEW = "0c7ad230c136ac9a2c7b552f094c445421a46b743588bfb63fa0e29bcda31c7f"
RUN = "1bed90286a2cad61eccffda5b9bafc44f6b97942407cf5ec7768dbf44085df8e"
PAPERS = (
    "d5530e4be9cf7721ac117eb05a96531a7609574b0e473b3d1228f54156f419b0",
    "df6c4dfe21f6b71922045e247a796a84da8df0d8bd26471bec0155fc9c00488f",
)
BANKS = (
    "c0c90b85223d94469dd646b15001e98977cdc78e0f08ecf8f837862f48b737b4",
    "d4fc62b4f829bc531466de25384121e1289da1b464942970a8fe5b10cd24c6a9",
)
BASE = "df6c7c72bc2b766f54df977d504b8ee000bcbe3a"
VERSION = "nexus-blind-solve/v1"
ROOT = Path(__file__).resolve().parents[2]
LEVEL = ROOT / "output/pdf/architect-release/level"
BANK = Path("D:/workshop/vce-bank/apex-athena-96aac03")
SOURCE = Path(
    "D:/workshop/vce-math-intelligence/engine/tmp-bench/sapience_checkpoints/athena_blind_frozen.json"
)
# First identifiable obstruction from the frozen trace, not a causal experiment.
# S semantic interpretation, M mathematical closure, V missing visual transport,
# C correct MC, P written result without method, X unsupported asserted result.
ROUTE = {
    "I": ("PS", "SSM", "SS", "SM", "SSS", "SMS", "MSM", "SSS"),
    "A": tuple("CCCSCCMSSCSSSMSSSSMV"),
    "B": ("VVVV", "SSMXSS", "VVVVV", "SSSSS", "MSSSS"),
}
OWNERS = {
    "C": "none",
    "P": "proof",
    "S": "semantic",
    "M": "closure",
    "V": "visual_transport",
    "X": "semantic_false_accept",
}
# Exact per-prediction bindings for the two manually reviewed written submissions.
WRITTEN = {
    ("I1", "a"): (
        "55bb20f51038ad1e96356a97459b0b49af24958b36cd19d9e4f2599d7d26b91f",
        (0, 1),
    ),
    ("B2", "d"): (
        "57868fa3660455a32047beb4a866515ef50117787db3cbcd1260281ff046dd07",
        (0, 0, 0),
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return sha(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def pinned(path, expected):
    data = path.read_bytes()
    require(sha(data) == expected, f"artifact mismatch: {path.name}")
    return data


def request(q):
    # Reconstruct the exact Phase VI benchmark adapter, including its omissions.
    return {
        "version": VERSION,
        "problem_id": q["record_id"],
        "subject": q["subject"],
        "question_type": q["question_type"],
        "marks": q["marks"],
        "student_text": q["text"],
        "parts": [
            {k: s[k] for k in ("label", "text", "marks")} for s in q["sub_parts"]
        ],
        "options": [],
        "visual_evidence": None,
        "has_figure": bool(q["figures"]),
        "formula_evidence_clean": q["evidence"]["question"] != "known_defect",
        "uncertainty_flags": q["evidence"]["defects"],
    }


def verify_record(q, r):
    pid = q["record_id"]
    sr = r["solve_result"]
    ir = sr["reasoning_ir"]
    require(
        pid == r["problem_id"] == sr["problem_id"] == ir["question_id"],
        "question identity",
    )
    require(
        r["request_version"] == r["contract_version"] == VERSION
        and r["engine_commit"] == BASE,
        "version",
    )
    require(canonical(request(q)) == r["input_sha256"], "input digest")
    require(
        canonical({k: v for k, v in sr.items() if k != "latency_ms"})
        == r["prediction_sha256"],
        "prediction digest",
    )
    require(
        r["isolation_attestation"]
        == {
            "independent_mode": True,
            "retrieval_disabled": True,
            "author_materials_excluded": True,
            "schema_extra_forbidden": True,
            "fresh_reasoner_instance": True,
            "retrieval_calls_during_solve": 0,
            "evidence_tier": "student_visible_only",
        },
        "attestation",
    )
    labels = [p["label"] for p in q["sub_parts"]] or ["main"]
    require(
        labels
        == [p["label"] for p in sr["part_results"]]
        == [g["part_label"] for g in ir["goals"]],
        "part linkage",
    )


def verify_inputs(frozen, bank, level):
    payload = json.loads(pinned(frozen, FROZEN))
    require(
        payload["contract_version"] == VERSION and payload["engine_commit"] == BASE,
        "snapshot",
    )
    records = payload["records"]
    require(
        payload["count"]
        == len(records)
        == len({r["problem_id"] for r in records})
        == 33,
        "count or duplicate",
    )
    end = datetime.fromisoformat(payload["frozen_at_utc"])
    lookup = {r["problem_id"]: r for r in records}
    run = json.loads(pinned(bank / "_run.json", RUN))
    require(
        run["integrity"] == "ok"
        and run["served_commit"] == "96aac03cf3c3ae2f97e83f3aafdec907ea04f62b",
        "TITAN run",
    )
    questions = {}
    for paper, (full, bank_sha) in enumerate(zip(PAPERS, BANKS, strict=True), 1):
        pinned(level / "student" / f"exam-{paper}.pdf", full)
        data = json.loads(pinned(bank / (full[:12] + ".bank.json"), bank_sha))
        require(data["paper"]["corpus"]["sha"] == full, "paper mismatch")
        for q in data["questions"]:
            section = q["section"] or "-"
            code = {"-": "I", "Section A": "A", "Section B": "B"}[section]
            n = int(q["question_number"])
            key = code + str(n)
            pid = f"{full[:12]}:{section}:{n}"
            require(
                (code == "I") == (paper == 1)
                and key not in questions
                and q["record_id"] == pid,
                "identity",
            )
            require(
                full == q["source"]["file_sha256"] == q["evidence"]["document_sha256"],
                "source mismatch",
            )
            r = lookup.pop(pid)
            require(datetime.fromisoformat(r["frozen_at_utc"]) <= end, "time order")
            verify_record(q, r)
            questions[key] = (q, r)
    require(
        not lookup
        and set(questions)
        == {k + str(i + 1) for k, rows in ROUTE.items() for i in range(len(rows))},
        "scope",
    )
    return questions


def booklet(level):
    manifest = json.loads(pinned(level / "review.json", REVIEW))
    docs = {}
    for key, info in manifest.items():
        role = "teacher" if key.startswith("marking") else "student"
        pinned(level / role / (key + ".pdf"), info["pdf"])
        docs[key] = pinned(level / "editable" / (key + ".typ"), info["source"]).decode()
    return docs


def rubric(docs):
    key = {
        int(n): choice
        for n, choice in re.findall(
            r"^\*(\d+)   ([A-E])\*", docs["marking-2"], re.MULTILINE
        )
    }
    require(set(key) == set(range(1, 21)), "MC key")
    rules = {}
    for paper, code in enumerate(("I", "B"), 1):

        def split(text):
            return re.split(r"#heading\[Question (\d+)\]\[\d+ marks\]", text)

        for kind in ("exam", "marking"):
            chunks = split(docs[f"{kind}-{paper}"])
            for n, body in zip(chunks[1::2], chunks[2::2], strict=True):
                name = code + n
                if kind == "exam":
                    rules[name] = {
                        label: int(m)
                        for label, m in re.findall(
                            r"#part\(\[([a-z])\.\],.*?,\[(\d+) marks?\],",
                            body,
                            re.DOTALL,
                        )
                    }
                else:
                    rows = Counter()
                    label = None
                    for marker in re.findall(r"^#mark\[([^\]]*)\]", body, re.MULTILINE):
                        label = marker.rstrip(".") or label
                        rows[label] += 1
                    require(rows == rules[name], "student/teacher marks " + name)
    return key, rules


def evaluate(questions, docs):
    keys, rules = rubric(docs)
    results = []
    for code, items in ROUTE.items():
        for n, route in enumerate(items, 1):
            name = code + str(n)
            q, r = questions[name]
            sr = r["solve_result"]
            mc = code == "A"
            limits = {"main": 1} if mc else rules[name]
            received = {s["label"]: s["marks"] for s in q["sub_parts"]} or {"main": 1}
            require(
                received == limits and sum(limits.values()) == q["marks"],
                "part marks " + name,
            )
            rows = []
            for tag, p in zip(route, sr["part_results"], strict=True):
                label = p["label"]
                require(label in limits, "label")
                maximum = limits[label]
                attempted = p["status"] == "solved_verified"
                require(attempted == (tag in "CPX"), "review scope drift")
                if not attempted:
                    require(
                        p["status"] == "abstained"
                        and not p["answer_latex"]
                        and not p["selected_mc_option"],
                        "nonempty abstention",
                    )
                    verdict, points, quality = (
                        "abstain",
                        [0] * maximum,
                        "not_applicable",
                    )
                elif mc:
                    require(
                        p["answer_latex"] == p["selected_mc_option"], "choice mismatch"
                    )
                    matched = p["selected_mc_option"] == keys[n]
                    verdict, points = ("full" if matched else "wrong"), [int(matched)]
                    quality = (
                        "exact_result"
                        if n in (1, 2)
                        else "choice_only"
                        if n == 5
                        else "numeric_trace"
                    )
                else:
                    binding, marks = WRITTEN[name, label]
                    require(
                        binding == r["prediction_sha256"] and len(marks) == maximum,
                        "manual decision mismatch",
                    )
                    verdict, points, quality = (
                        ("partial", list(marks), "result_only")
                        if tag == "P"
                        else ("wrong", list(marks), "nonresponsive_symbol")
                    )
                rows.append(
                    {
                        "label": label,
                        "status": verdict,
                        "earned": sum(points),
                        "available": maximum,
                        "rubric_credit": points,
                        "proof": quality,
                        "first_gap": OWNERS[tag],
                        "goal": p["goal_kind"],
                        "self_check": p["self_verification_status"],
                        "reason": p["abstention_reason"],
                    }
                )
            statuses = {s["status"] for s in rows}
            verdict = (
                "abstain"
                if statuses == {"abstain"}
                else "full"
                if statuses == {"full"}
                else "partial"
                if any(s["earned"] for s in rows)
                else "wrong"
            )
            results.append(
                {
                    "id": name,
                    "record_id": q["record_id"],
                    "input_sha256": r["input_sha256"],
                    "prediction_sha256": r["prediction_sha256"],
                    "reported": sr["overall_status"],
                    "status": verdict,
                    "earned": sum(s["earned"] for s in rows),
                    "available": q["marks"],
                    "parts": rows,
                }
            )
    return results


def grade(frozen, bank, level):
    questions = verify_inputs(frozen, bank, level)
    results = evaluate(questions, booklet(level))
    parts = [part for row in results for part in row["parts"]]
    require(
        len(parts) == 66 and sum(p["available"] for p in parts) == 120, "incomplete"
    )
    pinned(frozen, FROZEN)
    return {
        "protocol": "ATHENA-SAPIENCE-33-review-v1",
        "production": "HOLD",
        "formal_ten": False,
        "prediction_file": FROZEN,
        "author_review": REVIEW,
        "titan_run": RUN,
        "summary": {
            "questions": Counter(r["status"] for r in results),
            "parts": Counter(p["status"] for p in parts),
            "points": sum(r["earned"] for r in results),
            "out_of": 120,
            "first_gap": Counter(p["first_gap"] for p in parts),
            "proof": Counter(p["proof"] for p in parts),
        },
        "records": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--backup", action="store_true", help="audit the saved byte copy"
    )
    options = parser.parse_args()
    private = Path(os.environ["LOCALAPPDATA"]) / "ATHENA-grading" / "sapience-33"
    source = private / "original.json" if options.backup else SOURCE
    report = grade(source, BANK, LEVEL)
    private.mkdir(parents=True, exist_ok=True)
    output = private / ("replay.json" if options.backup else "grades.json")
    encoded = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode()
    if output.exists():
        require(output.read_bytes() == encoded, "existing grade differs")
    else:
        with output.open("xb") as file:
            file.write(encoded)
    print(output, sha(encoded), report["summary"])
