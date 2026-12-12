"""Metadata only. This module has no data reader, signing key or release action."""

import re


def triage(item, parents, withdrawn=()):
    reasons = set()

    def valid(h):
        return isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h)

    if item.get("kind") not in ("solution", "rubric", "examiner", "curriculum"):
        reasons.add("unknown_kind")
    if not valid(item.get("sha")) or item.get("sha") in withdrawn:
        reasons.add("identity")
    for evidence in (
        "rights",
        "source",
        "near_duplicate_review",
        "coverage_review",
        "version_review",
        "visual_review",
    ):
        if not valid(item.get(evidence)):
            reasons.add(evidence)
    if item.get("purpose") != "ATHENA_LOCAL_RESEARCH":
        reasons.add("purpose")
    if item.get("kind") == "curriculum":
        if (
            item.get("parents") != []
            or type(item.get("effective_from")) is not int
            or not valid(item.get("edition"))
        ):
            reasons.add("edition")
    else:
        links = item.get("parents")
        if (
            not isinstance(links, list)
            or not links
            or not all(valid(h) for h in links)
            or len(set(links)) != len(links)
        ):
            reasons.add("parent")
        else:
            for h in links:
                row = parents.get(h, {})
                if (
                    h in withdrawn
                    or row.get("set") != "dev"
                    or row.get("active") is not True
                    or row.get("sha") != h
                ):
                    reasons.add("parent")
                for field in (
                    "publisher",
                    "subject",
                    "year",
                    "sitting",
                    "paper",
                    "edition",
                ):
                    if not row.get(field) or row[field] != item.get(field):
                        reasons.add("ambiguous_link")
    if item.get("sealed_overlap") is not False:
        reasons.add("leakage")
    if item.get("student_data") is not False:
        reasons.add("privacy")
    return {
        "state": "QUARANTINE" if reasons else "AWAIT_CUSTODIAN",
        "reasons": sorted(reasons),
        "read": False,
    }


if __name__ == "__main__":
    print(triage({"kind": "curriculum", "parents": [], "effective_from": 2023}, {}))
