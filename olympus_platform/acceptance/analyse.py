"""Score a teaching-cycle run against the frozen protocol (protocol-teaching-2026-12-22.json).

python -m olympus_platform.acceptance.analyse RUN_DIR  -> RUN_DIR/metrics.json and RUN_DIR/metrics.md
Nothing is filtered: every part of every sitting is in a denominator, and each failure is listed.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from olympus_platform.acceptance.teaching_cycle import FAMILY

PROTOCOL = Path(__file__).with_name("protocol-teaching-2026-12-22.json")


def fam(cat: str) -> str | None:
    return FAMILY.get(cat)


def rate(n, d):
    return None if d == 0 else round(n / d, 3)


def analyse(run: Path) -> dict:
    R = json.loads((run / "results.json").read_text(encoding="utf-8"))
    rows, sittings = [], []
    for c, cyc in sorted(R["cycles"].items(), key=lambda kv: int(kv[0])):
        for sid, s in cyc.get("sittings", {}).items():
            sittings.append({"cycle": int(c), "student": sid, "pages": s["pages"], "seconds": s["seconds_machine"],
                             "withheld": len(s["first_grading"]["withheld_for_reading"]), "teacher_regrade": bool(s["teacher_regrade"])})
            for p in s["parts"]:
                rows.append({**p, "cycle": int(c), "student": sid})
    answered = [r for r in rows if r["answered"]]
    ocr_fail = [r for r in answered if not r["ocr_ok"]]
    link_fail = [r for r in answered if not r["linked"]]
    machine = [r for r in rows if r["final_method"] not in ("abstained", "not_attempted") and not r["withheld"] and r["reference"] is not None]
    within = [r for r in machine if abs(r["final_awarded"] - r["reference"]) <= 0.5]
    false_award = [r for r in machine if r["final_awarded"] - r["reference"] >= 1]
    false_deduct = [r for r in machine if r["reference"] - r["final_awarded"] >= 1]
    withheld = [r for r in answered if r["withheld"]]
    no_key = [r for r in rows if r["final_method"] == "abstained" and not r["withheld"] and r["answered"]]
    # teacher-corrected parts: marks after the regrade vs reference
    corrected = [r for r in rows if r["withheld"] and r["reference"] is not None and r["final_method"] not in ("abstained", "not_attempted")]
    # diagnosis: parts with a declared error and lost marks (by the reference)
    need = [r for r in answered if [e for e in r["intended_errors"] if e != "none"] and r["reference"] is not None and r["reference"] < r["marks"]]
    hit = [r for r in need if {fam(e) for e in r["intended_errors"]} & {fam(d) for d in r["diagnoses"]} - {None}]
    undetermined = [r for r in need if "undetermined" in r["diagnoses"]]
    # personal targeting (cycles >= 2): target nodes where the student earlier lost marks with a declared error
    lost_nodes = defaultdict(lambda: defaultdict(set))  # student -> cycle -> nodes
    for r in need:
        for n in r["nodes"][:2]:
            lost_nodes[r["student"]][r["cycle"]].add(n)
    tgt_total, tgt_hit, structures, new_struct = 0, 0, 0, 0
    for c, cyc in R["cycles"].items():
        plan = (cyc.get("plan") or {}).get("students", {})
        for sid, info in plan.items():
            new_struct += sum(info.get("new_structure", []))
            structures += len(info.get("new_structure", []))
            if int(c) < 2:
                continue
            earlier = set().union(*[v for k, v in lost_nodes[sid].items() if k < int(c)]) if lost_nodes[sid] else set()
            for ch in info.get("chosen", []):
                tgt_total += 1
                tgt_hit += ch["target"]["node"] in earlier
    iso = [i for cyc in R["cycles"].values() for i in cyc.get("isolation", [])]
    teacher_loop = [s for s in sittings if s["withheld"]]
    # POST-HOC diagnostic (not a protocol criterion): was the final LINE transcribed faithfully, even when the reader
    # kept words written around the result ('local max (0, 4)' for the result '(0, 4)')?
    def _n(x):
        return "".join((x or "").replace("^(-1)", "^-1").replace("$", "").split()).lower()

    faithful = [r for r in answered if r["ocr_ok"] or (_n(r["true_final"]) and _n(r["true_final"]) in _n(r["read_final"]))]
    m = {
        "posthoc_final_line_faithful": {"value": rate(len(faithful), len(answered)), "n": len(answered),
                                        "note": "post-hoc diagnostic, not a pre-registered criterion",
                                        "remaining": [{k: r[k] for k in ("cycle", "student", "part", "true_final", "read_final")}
                                                      for r in answered if r not in faithful]},
        "ocr_final_answer_accuracy": {"value": rate(len(answered) - len(ocr_fail), len(answered)), "n": len(answered),
                                      "failures": [{k: r[k] for k in ("cycle", "student", "part", "true_final", "read_final")} for r in ocr_fail][:40]},
        "part_linking": {"value": rate(len(answered) - len(link_fail), len(answered)), "n": len(answered),
                         "failures": [{k: r[k] for k in ("cycle", "student", "part")} for r in link_fail][:40]},
        "marking_agreement": {"value": rate(len(within), len(machine)), "n": len(machine)},
        "false_award_rate": {"value": rate(len(false_award), len(machine)), "n": len(machine),
                             "cases": [{k: r[k] for k in ("cycle", "student", "part", "final_awarded", "reference", "reference_reason", "step_assist")}
                                       for r in false_award]},
        "false_deduction_rate": {"value": rate(len(false_deduct), len(machine)), "n": len(machine),
                                 "cases": [{k: r[k] for k in ("cycle", "student", "part", "final_awarded", "reference", "reference_reason")}
                                           for r in false_deduct][:40]},
        "abstention_rate": {"value": rate(len(withheld), len(answered)), "n": len(answered), "withheld_for_reading": len(withheld),
                            "no_machine_key_parts": len(no_key)},
        "after_teacher_correction_within_half_mark": {"value": rate(sum(abs(r["final_awarded"] - r["reference"]) <= 0.5 for r in corrected), len(corrected)),
                                                      "n": len(corrected)},
        "step_assist_applied_parts": sum(1 for r in rows if r["step_assist"]),
        "diagnosis_recall": {"value": rate(len(hit), len(need)), "n": len(need), "undetermined": len(undetermined)},
        "personal_targeting": {"value": rate(tgt_hit, tgt_total), "n": tgt_total},
        "transfer_structure": {"value": rate(new_struct, structures), "n": structures},
        "isolation": {"value": all(i["ok"] for i in iso) if iso else None, "n": len(iso), "failed": [i for i in iso if not i["ok"]]},
        "teacher_loop": {"value": all(s["teacher_regrade"] for s in teacher_loop) if teacher_loop else None, "n": len(teacher_loop)},
        "seconds_per_paper": {"mean": rate(sum(s["seconds"] for s in sittings), len(sittings)), "max": max((s["seconds"] for s in sittings), default=None)},
        "pages": sum(s["pages"] for s in sittings), "sittings": len(sittings), "parts": len(rows),
        "model_step_failures": [{"cycle": int(c), "student": sid, **f} for c, cyc in R["cycles"].items()
                                for sid, st in cyc.get("sittings", {}).items()
                                for g in (st["first_grading"], st["teacher_regrade"] or {}) for f in g.get("model_failures", [])],
    }
    proto = json.loads(PROTOCOL.read_text(encoding="utf-8"))["criteria"]
    verdict = {}
    for k, c in proto.items():
        v = m.get(k, {}).get("value") if isinstance(m.get(k), dict) else None
        rule = c["pass"]
        if v is None:
            verdict[k] = "NOT MEASURED" if "no threshold" not in rule else "REPORTED"
        elif rule.startswith(">="):
            verdict[k] = "PASS" if v >= float(rule[2:]) else "FAIL"
        elif rule.startswith("<="):
            verdict[k] = "PASS" if v <= float(rule[2:]) else "FAIL"
        elif rule.startswith("="):
            verdict[k] = "PASS" if v == float(rule[1:].strip()) else "FAIL"
        elif rule.startswith("all"):
            verdict[k] = "PASS" if v is True else "FAIL"
        else:
            verdict[k] = "REPORTED"
    out = {"metrics": m, "verdict": verdict, "cycles_done": [k for k, v in R["cycles"].items() if v.get("done")],
           "errors": R.get("errors", []), "synthetic": True}
    (run / "metrics.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = ["# Teaching-loop acceptance (SIMULATED students, synthetic handwriting, model reference marks)", "",
             f"Cycles done: {', '.join(out['cycles_done'])} · sittings {m['sittings']} · pages {m['pages']} · parts {m['parts']}", "",
             "| criterion | value | n | rule | verdict |", "|---|---|---|---|---|"]
    for k, c in proto.items():
        mv = m.get(k, {})
        lines.append(f"| {k} | {mv.get('value') if isinstance(mv, dict) else mv} | {mv.get('n', '') if isinstance(mv, dict) else ''} | {c['pass']} | {verdict[k]} |")
    (run / "metrics.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(analyse(Path(sys.argv[1]))["verdict"], indent=1))
