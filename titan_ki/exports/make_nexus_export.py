"""Write the NEXUS difficulty handoff: every Methods report record, grouped by match quality.

usage: python -I -B titan_ki/exports/make_nexus_export.py   (writes nexus_mm_difficulty_v1.json beside this file)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from titan_ki.service import call  # noqa: E402

FIELDS = ["item_id", "paper", "report_item", "year", "exam", "sitting", "item_position", "max_mark",
          "observed_facility", "facility_method", "facility_from_distribution", "facility_from_official_mean",
          "official_mean_mark", "mean_from_distribution", "mean_gap_distribution_minus_official", "rounding_bound",
          "within_rounding", "mark_distribution_pct", "pct_sum", "mc_distractor_shares_desc", "mc_no_response_share",
          "sample_size", "observed_discrimination", "missing_reason", "match", "match_rule", "bank_marks", "features",
          "evidence_source", "population", "locator"]


def flat_features(f, max_mark, vocab):
    """Numeric pre-exam features from question content only (no report statistic, no position)."""
    if not f:
        return None
    out = {"max_mark": float(max_mark or 0), "has_figure": float(bool(f.get("has_figure"))),
           "dependency_in_degree": float(f.get("dependency_in_degree") or 0),
           "n_math_objects": float(len(f.get("math_objects") or [])), "n_tasks": float(len(f.get("tasks") or [])),
           "n_cues": float(len(f.get("cues") or []))}
    for k, v in (f.get("question_cognitive") or {}).items():
        if isinstance(v, bool):
            out[f"cog:{k}"] = float(v)
    out["cog:exact_vs_approx"] = float(bool((f.get("question_cognitive") or {}).get("exact_vs_approx")))
    for kind, key in (("obj", "math_objects"), ("task", "tasks")):
        have = set(f.get(key) or [])
        for name in vocab[kind]:
            out[f"{kind}:{name}"] = float(name in have)
    for a in vocab["aos"]:
        out[f"aos:{a}"] = float(f.get("area_of_study") == a)
    out["qtype:extended"] = float(f.get("question_type") == "extended response")
    out["qtype:mc"] = float(f.get("question_type") == "multiple choice")
    return out


def main():
    env = call("get_difficulty_evidence", {"subject": "MM", "limit": 100000})
    rows = env["result"]["items"]
    feats = [r.get("features") or {} for r in rows]
    vocab = {"obj": sorted({o for f in feats for o in f.get("math_objects") or []}),
             "task": sorted({t for f in feats for t in f.get("tasks") or []}),
             "aos": sorted({f["area_of_study"] for f in feats if f.get("area_of_study")})}
    for r in rows:
        r["features_flat"] = flat_features(r.get("features"), r.get("max_mark"), vocab)
    groups = {k: [{f: r.get(f) for f in FIELDS + ["features_flat"]} for r in rows if r.get("match") == k]
              for k in ("exact", "medium", "none")}
    out = {
        "schema": "titan-ki/nexus-difficulty-export/v1", "service_api": env["api_version"], "data_version": env["data_version"],
        "data_class": env["data_class"], "subject": "MM", "total": len(rows), "counts": {k: len(v) for k, v in groups.items()},
        "use": ["observed_facility is real student performance (population marginal statistics); use it as the target, "
                "never replace it with a model label",
                "train or calibrate on match=exact; treat medium as label-uncertain; none has no Dev item and only report-level fields",
                "item_position is not difficulty", "sample_size and observed_discrimination are not published (null, with reason)",
                "features is nested (lists and dicts); features_flat is the same content as numeric columns (one-hot objects, "
                "tasks, area, cognitive flags, counts). Taking only scalar entries of features keeps 2 of them "
                "(has_figure, dependency_in_degree)",
                "load this file at a pinned TITAN commit (titan_ki/PIN.json), not from a working tree"],
        "features_flat_columns": sorted(next(r["features_flat"] for r in rows if r.get("features_flat"))),
        "match_definitions": {"exact": "report question/part label found in the Dev parse and the parsed part marks equal the report maximum",
                              "medium": "report part mapped to its parent part because the parse merged sub-parts",
                              "none": "no Dev item with this label (parse gap); report statistics kept"},
        "facility_definition": env["result"]["notes"], "sources": env["provenance"], "missing": env["missing"],
        "records": groups,
    }
    Path(__file__).with_name("nexus_mm_difficulty_v1.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["data_version"], out["counts"])


if __name__ == "__main__":
    main()
