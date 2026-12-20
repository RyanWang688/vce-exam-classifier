"""Regenerate titan_ki/examples/*.json: one real request and a trimmed response per capability.

usage: python -I -B titan_ki/examples/refresh.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from titan_ki import service, tei  # noqa: E402


def trim(v):
    if isinstance(v, list):
        return [trim(x) for x in v[:3]] + ([f"... {len(v) - 3} more"] if len(v) > 3 else [])
    if isinstance(v, dict):
        out = {k: trim(v[k]) for k in list(v)[:30]}
        if len(v) > 30:
            out["..."] = f"{len(v) - 30} more keys"
        return out
    return v


def main():
    reqs = {p.stem: json.loads(p.read_text(encoding="utf-8"))["request"] for p in HERE.glob("*.json")}
    paper = {"subject": "MM", "exam": "2", "items": tei.reference_papers("MM", "2")[0]["items"]}
    shown_paper = {"paper": {"subject": "MM", "exam": "2", "items": f"<{len(paper['items'])} structure-only items of a real VCAA paper>"}}
    reqs.update({
        "get_curriculum": {"subject": "MM", "types": ["area_of_study", "content"]},
        "get_exam_spec": {"subject": "MM"},
        "get_exam_blueprint": {"subject": "MM", "exam": "2"},
        "get_question_design_priors": {"subject": "MM", "exam": "2"},
        "check_originality_risk": {"candidate": {"question_type": "extended response",
                                                 "math_objects": ["derivative", "polynomial", "optimisation"],
                                                 "parts": [{"marks": 1, "tasks": ["state_write"]}, {"marks": 2, "tasks": ["differentiate"]},
                                                           {"marks": 3, "tasks": ["find_determine"]}],
                                                 "solution_operations": ["differentiate", "solve_equation"]}}})
    for cap, req in sorted(reqs.items()):
        if cap == "check_blueprint_conformance":
            env = service.call(cap, {"paper": paper})
            env["request"] = req = shown_paper
        else:
            env = service.call(cap, req)
        (HERE / f"{cap}.json").write_text(json.dumps({"request": req, "response_trimmed": trim(env)}, indent=1, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
        print(cap, env["status"])


if __name__ == "__main__":
    main()
