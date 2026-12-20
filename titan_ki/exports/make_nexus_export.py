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


def main():
    env = call("get_difficulty_evidence", {"subject": "MM", "limit": 100000})
    rows = env["result"]["items"]
    groups = {k: [{f: r.get(f) for f in FIELDS} for r in rows if r.get("match") == k] for k in ("exact", "medium", "none")}
    out = {
        "schema": "titan-ki/nexus-difficulty-export/v1", "service_api": env["api_version"], "data_version": env["data_version"],
        "data_class": env["data_class"], "subject": "MM", "total": len(rows), "counts": {k: len(v) for k, v in groups.items()},
        "use": ["observed_facility is real student performance (population marginal statistics); use it as the target, "
                "never replace it with a model label",
                "train or calibrate on match=exact; treat medium as label-uncertain; none has no Dev item and only report-level fields",
                "item_position is not difficulty", "sample_size and observed_discrimination are not published (null, with reason)"],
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
