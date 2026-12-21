"""Post-freeze TEI review. Input contains only structure, never student or teacher content."""

import json
import re
import sys

from audit import read
from engines import HOME, QUAL, digest, require, run
from press import put

RELEASE = "3329e291d642f3bc6dae098d92e4a45bc660ef24"
CODE = "98d666538a2516ca11f29af28dae4467e6b25884"
DATA = "tki-6a8ea31066886d26"


def review(name):
    require(re.fullmatch("[A-Za-z0-9_-]+", name), "name")
    pin = json.loads(run(["git", "show", RELEASE + ":titan_ki/PIN.json"]))
    require(
        pin["commit"] == CODE
        and pin["data_version"] == DATA
        and pin["contract_version"] == QUAL["knowledge"],
        "release mismatch",
    )
    # Separate post-study process, never imported into the frozen planner.
    import knowledge

    require(
        "titan_ki" not in sys.modules and __name__ == "__main__",
        "isolated process required",
    )
    knowledge.REF = RELEASE
    server = knowledge.connect()

    def call(key, **kw):
        env = server.call(key, kw)
        require(
            env["status"] == "ok"
            and env["read_only"]
            and env["data_class"] == "real_derived"
            and env["source"]["commit"] == CODE
            and env["source"]["code_matches_pinned_commit"]
            and env["data_version"] == DATA
            and env["contract_version"] == QUAL["knowledge"]
            and env["api_version"] == QUAL["api"],
            "contract",
        )
        return env["result"]

    base = HOME / name
    require(read(base, "inputs")["lock"] == QUAL, "wrong study")
    out = {"release": RELEASE, "pin": pin, "post_freeze": True, "exams": {}}
    for n in "12":
        bp = call("get_exam_blueprint", subject="MM", exam=n)
        bounds = bp["dependency_structure_reference"]["real_paper_range"]
        rows = []
        for info in read(base, "summary"):
            if info["arm"] != "C" or info.get("failed"):
                continue
            folder = base / "C" / info["folder"]
            paper = read(folder, "structure-" + n)
            assessment = read(folder, "assessment")
            require(
                digest(assessment) == read(folder, "qualification")["assessment"],
                "assessment changed",
            )
            plans = assessment["plans"]
            for q in paper["items"]:
                groups = plans[q["id"]][1]
                q["tasks"] = sorted({t for group in groups for t in group})
                for p, ts in zip(q["parts"], groups):
                    p["tasks"] = ts
                q["cognitive"] = {
                    "multi_step": q["multi_step"],
                    "reasoning": bool(
                        set(q["tasks"]) & {"show_that", "prove", "explain_justify"}
                    ),
                    "parameter_analysis": "equation_solving" in plans[q["id"]][0]
                    or q["id"] == "B5",
                }
            # Do not assert completeness for inferred author edges.
            score = call("check_blueprint_conformance", paper=paper)
            require(
                "dependency_density" in score["summary"]["not_assessed"],
                "missing-label handling",
            )
            cr = [q for q in paper["items"] if len(q["parts"]) >= 2]
            share = sum(len({e[1] for e in q["dependency_edges"]}) for q in cr) / sum(
                len(q["parts"]) for q in cr
            )
            rows.append(
                {
                    "seed": info["seed"],
                    "binding": info["binding"],
                    "summary": score["summary"],
                    "unadjudicated_author_share": share,
                }
            )
        out["exams"][n] = {"reference": bounds, "rows": rows}
        print(n, bounds, [r["unadjudicated_author_share"] for r in rows])
    print(put(HOME / (name + "-" + RELEASE[:7] + ".json"), out))


if __name__ == "__main__":
    review(sys.argv[1])
