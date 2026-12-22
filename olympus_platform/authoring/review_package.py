"""Teacher certification package for a generated examination (olympus-review-package/1).

python -m olympus_platform.authoring.review_package EXAM_DIR

No teacher has certified the generated examinations, so they are FROZEN: this writes EXAM_DIR/review-package/ with
the student and teacher editions, one review sheet per item (machine evidence: CAS verification, independent
solver, reviewer findings, parts that need a teacher), a certification form for the teacher to fill in (correctness,
curriculum fit, difficulty 1-5 per item, whole-paper difficulty against the blueprint target) and a sha256
manifest. Nothing is published until a teacher returns the form.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

from olympus_platform.authoring.exam import blueprint, paper

TARGET_FACILITY = {1: 0.506, 2: None}  # TITAN blueprint target for Exam 1; Exam 2 target not set by the blueprint


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(exam_dir: Path) -> Path:
    state = json.loads((exam_dir / "exam.json").read_text(encoding="utf-8"))
    n = state["exam"]
    ex = paper(exam_dir)  # refuses an incomplete examination
    out = exam_dir / "review-package"
    out.mkdir(exist_ok=True)
    for f in (exam_dir / "press").glob("*.pdf"):
        shutil.copy2(f, out / f.name)
    sheets, form = [], {"package": "olympus-review-package/1", "exam": n, "status": "FROZEN — awaiting teacher certification",
                        "teacher": "", "date": "", "items": [], "paper": {
                            "difficulty_1_to_5": None, "estimated_facility_0_to_1": None,
                            "blueprint_target_facility": TARGET_FACILITY[n], "time_appropriate": None,
                            "decision": "certify | revise | reject", "notes": ""}}
    for slot in blueprint(n)["slots"]:
        rec = state["slots"][slot.id]["final"]
        item, rv = rec["item"], (rec.get("review") or {}).get("data") or rec.get("review") or {}
        comp = ((rec.get("solver") or {}).get("comparison") or {}).get("parts", {})
        ver = (rec.get("verification") or {}).get("parts", {})
        rejected_before = [r for r in state["slots"][slot.id]["runs"] if r["status"] not in ("ACCEPTED", "TEACHER_REVIEW_PARTS")]
        sheets.append(
            f"## {slot.id} · {slot.marks} marks · {slot.kind.replace('_', ' ')} · {', '.join(slot.nodes)}\n\n"
            f"- Item id `{rec['id']}`; status **{rec['status']}**; regenerations before acceptance: {len(rejected_before)}\n"
            f"- Machine checks per part: " + ", ".join(f"({k}) {ver.get(k, '?')} / solver {comp.get(k, '?')}" for k in sorted(ver)) + "\n"
            f"- Parts needing a teacher (show-that / explain): {', '.join(rec.get('teacher_review_parts') or []) or 'none'}\n"
            f"- Reviewer (model): verdict {rv.get('verdict', '?')}, difficulty {rv.get('difficulty_1_to_5', '?')}/5, "
            f"about {rv.get('estimated_minutes', '?')} min, teaching value: {str(rv.get('teaching_value', ''))[:200]}\n"
            f"- Reviewer issues: {'; '.join(str(x) for x in (rv.get('issues') or [])) or 'none'}\n"
            f"- Edits after acceptance: {'; '.join(rec.get('edits', [])) or 'none'}\n"
            f"- Notes for the teacher: {'; '.join(rec.get('teacher_notes', [])) or 'none'}\n"
            f"- Design: {item.get('design', {}).get('reasoning_path', '')[:400]}\n")
        form["items"].append({"slot": slot.id, "item": rec["id"], "marks": slot.marks, "model_difficulty": rv.get("difficulty_1_to_5"),
                              "mathematically_correct": None, "curriculum_fit": None, "unambiguous": None,
                              "difficulty_1_to_5": None, "marking_guide_ok": None, "decision": "certify | revise | reject",
                              "notes": ""})
    md = [f"# Teacher review package — Mathematical Methods Examination {n} (OLYMPUS original)", "",
          ("**Status: FROZEN.** These items were written by AI and checked by CAS, an independent solver and a model "
          "reviewer. They are not certified. A teacher must confirm correctness and difficulty before any use with "
          "students. Production: HOLD."), "",
          (f"Total marks {ex['marks']}; writing time {ex['minutes']} min; technology {ex['technology']}. "
          f"Blueprint target facility: {TARGET_FACILITY[n] if TARGET_FACILITY[n] is not None else 'not set'}."), "",
          ("How to certify: read the student edition as a candidate would, then the teacher edition; fill in "
          "`certification-form.json` (every item, then the paper) and return it. An item marked revise or reject is "
          "regenerated, never silently dropped."), "", *sheets]
    (out / "REVIEW.md").write_text("\n".join(md), encoding="utf-8")
    (out / "certification-form.json").write_text(json.dumps(form, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "exam-state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    man = {f.name: _sha(f) for f in sorted(out.iterdir()) if f.is_file() and f.name != "MANIFEST.json"}
    (out / "MANIFEST.json").write_text(json.dumps({"frozen": True, "files": man}, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
