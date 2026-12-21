"""Build and query a versioned local Examination Grammar from cached Dev evidence."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .corpus import SPLIT_SHA, TITAN_COMMIT
from .reconstruction import manifest_rows

SCHEMA = "oracle-examination-grammar/v1"
PROFILE = ("Exam 1", "Exam 2 / A", "Exam 2 / B")
COHORT_SIZE = {"audit": 150, "visual": 100}
FIELDS = (
    "knowledge",
    "micro_skill",
    "objects_constraints",
    "context_role",
    "visual_role",
    "reasoning",
    "subpart_dependencies",
    "scoring_evidence",
    "misconceptions",
    "distractors",
    "transfer",
)
SOURCE_FIELDS = (
    "statement",
    "formula",
    "conditions",
    "figure",
    "parts",
    "marks",
    "label",
)
TIERS = {"AUTOMATIC", "SOURCE_CHECK", "RESEARCH_JUDGMENT", "INDEPENDENT_REVIEW"}
VISUAL_ROLES = {"A", "B", "C", "D", "E", "NONE"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def identity(row):
    return row["source_sha"], row["question_anchor"]


def authorised(row, allowed):
    sha, anchor = identity(row)
    entry = allowed.get(sha)
    if (
        not entry
        or not isinstance(anchor, str)
        or not anchor
        or row["year"] != entry["year"]
        or row["mode"] not in PROFILE
        or (row["mode"] == "Exam 1") != (str(entry["exam"]) == "1")
    ):
        raise ValueError("An evidence record is outside the frozen Methods Dev scope.")


def curriculum(source):
    if source["year"] < 2023 or (source["year"] == 2023 and source["sitting"] == "NHT"):
        return "previous design"
    if source["year"] > 2023 or source["sitting"] == "main":
        return "current design"
    return "UNKNOWN"


def build(split, cached, seed, inherited, revisions=()):
    from .corpus import SAMPLE_BOOKLETS

    allowed = {
        sha: p
        for sha, p in manifest_rows(split).items()
        if p["publisher"] == "vcaa"
        and p["subject_hint"] == "Mathematical Methods"
        and p["input_type"] == "vce"
        and sha not in SAMPLE_BOOKLETS
    }
    records = {}
    for cohort, expected in COHORT_SIZE.items():
        rows = cached[cohort]
        if len(rows) != expected or len({identity(r) for r in rows}) != expected:
            raise ValueError(f"The frozen {cohort} cohort is duplicated or incomplete.")
        for row in rows:
            authorised(row, allowed)
            if cohort == "audit" and row["year"] < 2023:
                raise ValueError(
                    "The current-study cohort contains a historical paper."
                )
            key = identity(row)
            record = records.setdefault(
                key,
                {
                    "source": {
                        k: row[k]
                        for k in (
                            "source_sha",
                            "question_anchor",
                            "year",
                            "mode",
                            "sitting",
                        )
                    },
                    "cohorts": [],
                    "automatic": row["observations"],
                    "mechanism": None,
                    "fidelity": {},
                },
            )
            if record["automatic"] != row["observations"]:
                raise ValueError("Cached evidence disagrees for the same question.")
            record["cohorts"].append(cohort)

    seen = set()
    for code, source in seed:
        key = identity(source)
        if (
            code in seen
            or code not in inherited
            or "visual" not in records.get(key, {}).get("cohorts", ())
        ):
            raise ValueError("Inherited ORACLE II study locator is inconsistent.")
        seen.add(code)
        records[key]["mechanism"] = dict(
            inherited[code],
            id=code,
            tier="RESEARCH_JUDGMENT",
            visual_tier="SOURCE_CHECK",
            origin="ORACLE II",
        )
    if seen != set(inherited):
        raise ValueError("Inherited evidence is incomplete.")

    for review in revisions:
        record = records[identity(review["source"])]
        mechanism = review.get("mechanism")
        if mechanism is not None:
            if (
                mechanism.get("tier") not in {"RESEARCH_JUDGMENT", "INDEPENDENT_REVIEW"}
                or mechanism.get("visual_tier")
                not in {"SOURCE_CHECK", "INDEPENDENT_REVIEW"}
                or set(FIELDS) - mechanism.keys()
                or mechanism["visual_role"] not in VISUAL_ROLES | {"UNKNOWN"}
            ):
                raise ValueError(
                    "The mechanism is missing a field, evidence tier or supported visual role."
                )
            if record["mechanism"] is not None:
                raise ValueError(
                    "Keep existing judgments and introduce corrections in a new schema revision."
                )
            record["mechanism"] = mechanism
        for name, verdict in review.get("fidelity", {}).items():
            if (
                name not in SOURCE_FIELDS
                or verdict.get("tier") not in {"SOURCE_CHECK", "INDEPENDENT_REVIEW"}
                or verdict.get("value")
                not in {"MATCH", "MISMATCH", "UNKNOWN", "NOT_APPLICABLE"}
                or not verdict.get("reference")
                or name in record["fidelity"]
            ):
                raise ValueError(
                    "The source verdict must be unique and carry a source reference."
                )
            record["fidelity"][name] = verdict
    return {
        "schema": SCHEMA,
        "split_sha256": SPLIT_SHA,
        "titan_commit": TITAN_COMMIT,
        "records": [records[key] for key in sorted(records)],
    }


def counts(snapshot):
    records = snapshot["records"]
    summary = {}
    for mode in PROFILE:
        rows = [r for r in records if r["source"]["mode"] == mode]
        audit = [r for r in rows if "audit" in r["cohorts"]]
        visual = [r for r in rows if "visual" in r["cohorts"]]
        summary[mode] = {
            "audit": len(audit),
            "visual": len(visual),
            "audit_curriculum": dict(Counter(curriculum(r["source"]) for r in audit)),
            "mechanism_in_audit": sum(r["mechanism"] is not None for r in audit),
            "mechanism_all": sum(r["mechanism"] is not None for r in rows),
            "visual_roles": dict(
                Counter(
                    r["mechanism"]["visual_role"] if r["mechanism"] else "UNKNOWN"
                    for r in visual
                )
            ),
            "field_verdicts": dict(
                Counter(v["value"] for r in audit for v in r["fidelity"].values())
            ),
            "complete_fidelity_in_audit": sum(
                len(r["fidelity"]) == len(SOURCE_FIELDS)
                and all(v["value"] != "UNKNOWN" for v in r["fidelity"].values())
                for r in audit
            ),
            "independent_mechanisms": sum(
                r["mechanism"] is not None
                and r["mechanism"]["tier"] == "INDEPENDENT_REVIEW"
                for r in rows
            ),
        }
    return {"unique_records": len(records), "modes": summary}


def store(snapshot, folder):
    folder = folder.resolve()
    if any((parent / ".git").exists() for parent in (folder, *folder.parents)):
        raise ValueError("Keep source-level Grammar outside Git.")
    raw = json.dumps(
        snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    digest = sha256(raw).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"grammar-v1-{digest}.json"
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Existing snapshot has the wrong digest.")
    else:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.replace(path)
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build")
    for name in ("split", "cached", "seed", "inherited", "folder"):
        make.add_argument(name, type=Path)
    make.add_argument("--revisions", type=Path)
    query = sub.add_parser("query")
    query.add_argument("snapshot", type=Path)
    query.add_argument("--mode", choices=PROFILE)
    query.add_argument("--role", choices=sorted(VISUAL_ROLES | {"UNKNOWN"}))
    query.add_argument("--cohort", choices=tuple(COHORT_SIZE))
    args = parser.parse_args()
    if args.command == "build":
        snapshot = build(
            args.split,
            read(args.cached),
            read(args.seed),
            read(args.inherited),
            read(args.revisions) if args.revisions else (),
        )
        payload = counts(snapshot) | {"snapshot_sha256": store(snapshot, args.folder)}
    else:
        snapshot = read(args.snapshot)
        if snapshot.get("schema") != SCHEMA:
            raise ValueError("Unsupported Grammar version.")
        payload = counts(
            snapshot
            | {
                "records": [
                    r
                    for r in snapshot["records"]
                    if (not args.mode or r["source"]["mode"] == args.mode)
                    and (not args.cohort or args.cohort in r["cohorts"])
                    and (
                        not args.role
                        or (r["mechanism"] or {}).get("visual_role", "UNKNOWN")
                        == args.role
                    )
                ]
            }
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
