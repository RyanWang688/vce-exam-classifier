"""Metadata-only triage for a proposed ten-item run. No access to questions or keys."""

import json
import re
import sys
from pathlib import Path

EXPOSED = frozenset(
    (
        "d5530e4be9cf7721ac117eb05a96531a7609574b0e473b3d1228f54156f419b0",
        "df6c4dfe21f6b71922045e247a796a84da8df0d8bd26471bec0155fc9c00488f",
    )
)
RECEIPTS = {
    "custodian",
    "isolation",
    "build",
    "rubric_commitment",
    "family_review",
    "input_signature",
}
ITEM = {
    "id",
    "paper_sha256",
    "request_sha256",
    "evidence_status",
    "visual_role",
    "visual_sha256",
    "page_chain_sha256",
    "response_kind",
}


def triage(bundle):
    def digest(x):
        return (
            isinstance(x, str)
            and bool(re.fullmatch("[a-f0-9]{64}", x))
            and x != "0" * 64
        )

    if (
        not isinstance(bundle, dict)
        or set(bundle) != {"protocol", "receipts", "items"}
        or bundle["protocol"] != "convergence-ten/proposal-1"
    ):
        return ["envelope"]
    errors = set()
    receipts = bundle["receipts"]
    if (
        not isinstance(receipts, dict)
        or set(receipts) != RECEIPTS
        or not all(map(digest, receipts.values()))
        or len(set(receipts.values())) != len(RECEIPTS)
    ):
        errors.add("receipt references")
    items = bundle["items"]
    if not isinstance(items, list) or len(items) != 10:
        return sorted(errors | {"count"})
    seen = set()
    for row in items:
        if not isinstance(row, dict) or set(row) != ITEM:
            errors.add("fields")
            continue
        if not isinstance(row["id"], str) or not re.fullmatch(
            "[a-f0-9]{32}", row["id"]
        ):
            errors.add("anonymous id")
        if not all(
            digest(row[k])
            for k in ("paper_sha256", "request_sha256", "page_chain_sha256")
        ):
            errors.add("digest")
            continue
        if row["paper_sha256"] in EXPOSED:
            errors.add("development paper")
        for key in ("id", "request_sha256"):
            if not isinstance(row[key], str) or row[key] in seen:
                errors.add("duplicate or invalid")
            else:
                seen.add(row[key])
        if row["evidence_status"] != "question_confirmed":
            errors.add("source unconfirmed")
        if row["response_kind"] not in (
            "result",
            "working",
            "explanation",
            "choice",
            "sketch",
        ):
            errors.add("task type")
        role = row["visual_role"]
        if role not in ("none", "workspace", "essential") or (
            not digest(row["visual_sha256"])
            if role == "essential"
            else row["visual_sha256"] is not None
        ):
            errors.add("visual evidence")
    return sorted(errors)


if __name__ == "__main__":
    reasons = triage(json.loads(Path(sys.argv[1]).read_bytes()))
    print(
        json.dumps(
            {
                "state": "BLOCKED" if reasons else "PENDING_CUSTODIAN_CHECK",
                "errors": reasons,
                "admitted": False,
            }
        )
    )
    sys.exit(1 if reasons else 0)
