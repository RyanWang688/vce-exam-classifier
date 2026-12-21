"""Consume the immutable P7 release through the pinned MIE launcher. Aggregate output only."""

import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from mie.math_semantic import parse_to_canonical_ir
from vce_pie.oracle.corpus import SPLIT_SHA

DIGEST = "f8dc40b4c220611b674b397ee1ec0ee5ef1220538613b70d79beaaa7f39a6633"
PARSER = "217f975110b5faa4deefbe9b5edb37594ed3b4ca"


def checked(path, digest):
    data = Path(path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Unrecognised frozen input")
    return data


def replay(index, event):
    key = event["occurrence_id"]
    old, new = (event[k]["content_fingerprint"] for k in ("from", "to"))
    if index.get(key) != old:
        raise ValueError("Stale predecessor")
    index.pop(key, None)
    if new:
        index[key] = new


def run(path):
    manifest = json.loads(
        checked(
            Path(__file__).resolve().parents[2]
            / "tools/corpus/split-2026-12-01-v4.json",
            SPLIT_SHA,
        )
    )
    dev = {p["sha"] for p in manifest["papers"] if p["set"] == "dev"}
    records = list(map(json.loads, checked(path, DIGEST).splitlines()))
    counts, events, risks, cache = Counter(), Counter(), Counter(), {}
    for r in records:
        if (
            r["contract"] != "evidence-slice/v1"
            or r["slice"]["version"] != "1.0.0"
            or r["slice"]["parser_commit"] != PARSER
            or r["dataset"]["set"] != "dev"
            or r["document"]["sha256"] not in dev
        ):
            raise ValueError("Provenance mismatch")
        expected = {f["occurrence_id"]: f["content_fingerprint"] for f in r["formulas"]}
        # Reconstruct only the affected predecessor slots from published deltas.
        state = expected.copy()
        for e in r["events"]:
            state.pop(e["occurrence_id"], None)
            if old := e["from"]["content_fingerprint"]:
                state[e["occurrence_id"]] = old
        for e in r["events"]:
            replay(state, e)
            events[e["event"]] += 1
        if state != expected:
            raise ValueError("Fingerprint reconciliation failed")
        u = r["uncertainty"]["missing_information"]
        risks[u] += 1
        counts["records"] += 1
        counts["figure_records"] += bool(r["dependencies"]["figures"])
        counts["table_records"] += bool(r["dependencies"]["tables"])
        counts["glyph_candidates"] += len(r["glyph_candidates"])
        counts["structures"] += len(r["structures"])
        counts["conflicted"] += bool(r["conflicts"])
        eligible = u == "none_detected" and not r["conflicts"]
        ok = 0
        for f in r["formulas"]:
            raw = f["latex"]
            if raw not in cache:
                cache[raw] = parse_to_canonical_ir(raw).parse_ok
            ok += cache[raw]
        counts["parsed"] += ok
        counts["formulas"] += len(expected)
        all_ok = bool(expected) and ok == len(expected)
        counts["all_parsed"] += all_ok
        counts["all_parsed_but_W"] += all_ok and r["verdict"]["whole_question"] == "W"
        counts["unflagged_W"] += eligible and r["verdict"]["whole_question"] == "W"
        counts["excluded_from_mechanism_learning"] += (
            not eligible or not all_ok or r["verdict"]["whole_question"] != "C"
        )
    return {
        "counts": counts,
        "events": events,
        "risk": risks,
        "unique_inputs": len(cache),
        "digest": DIGEST,
        "whole_question_validation": "BLOCKED",
    }


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=2))
