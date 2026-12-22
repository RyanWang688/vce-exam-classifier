"""Complete original examinations from a TITAN blueprint (olympus-exam/1).

python -m olympus_platform.authoring.exam OUT --exam 1|2 [--max-usd N]

Each blueprint slot is authored and verified by the authoring pipeline. A slot that ends REJECTED is
regenerated from scratch (up to `--slot-tries` times); it is never dropped, so an examination is complete
only when every slot holds an accepted item and the marks add up to the blueprint. Everything is resumable:
exam.json is rewritten after every slot.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from olympus_platform.authoring.pipeline import Slot, produce, recheck
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.gateway.tasks import live_providers, spent

A1, A2, A3, A4 = (f"VCE.MM.U34.AOS{i}" for i in range(1, 5))

# Exam 1: 40 marks, 60 minutes, technology-free; question marks follow the historical written structure
# (3,4,4,4,5,6,6,8) recorded in the TITAN-derived blueprint; area marks target AOS1 8, AOS2 10, AOS3 14, AOS4 8.
EXAM1 = [
    ("1", "short_answer", 3, [f"{A3}.C02", f"{A3}.C03"], "foundation", "differentiation rules, evaluating a derivative"),
    ("2", "short_answer", 4, [f"{A2}.C04", f"{A2}.C05"], "standard", "solving an exponential, logarithmic or circular equation exactly"),
    ("3", "short_answer", 4, [f"{A4}.C02", f"{A4}.C03", f"{A4}.C04"], "standard", "discrete random variable: distribution, mean or probability"),
    ("4", "short_answer", 4, [f"{A2}.C02", f"{A2}.C03"], "standard", "inverse or composite functions with domains"),
    ("5", "short_answer", 5, [f"{A3}.C06", f"{A3}.C09", f"{A3}.C10"], "standard", "antiderivatives, definite integrals or area"),
    ("6", "extended_response", 6, [f"{A1}.C01", f"{A1}.C03", f"{A1}.C04"], "standard", "graph features and transformations"),
    ("7", "extended_response", 6, [f"{A4}.C09", f"{A4}.C10", f"{A4}.C11"], "discriminating", "continuous random variable, by hand"),
    ("8", "extended_response", 8, [f"{A3}.C04", f"{A3}.C05", f"{A1}.C06", f"{A2}.C05"], "discriminating",
     "tangents, stationary points and a parameter family; reasoning about conditions"),
]

# Exam 2: 80 marks, 120 minutes, CAS; 20 one-mark multiple-choice questions and five extended-response questions
# of 10-14 marks; area marks target AOS1 22, AOS2 7, AOS3 35, AOS4 16.
MC_TOPICS = [
    ([f"{A1}.C02", f"{A1}.C04"], "maximal domain or range of a transformed function"),
    ([f"{A1}.C03"], "sequence of transformations mapping one graph to another"),
    ([f"{A1}.C05"], "features of a sum, product or composite graph"),
    ([f"{A1}.C02"], "period, amplitude or range of a circular function"),
    ([f"{A1}.C06"], "choosing a model from given information"),
    ([f"{A2}.C01"], "polynomial roots and a parameter"),
    ([f"{A2}.C02"], "inverse function existence condition"),
    ([f"{A2}.C06"], "simultaneous linear equations with no or infinitely many solutions"),
    ([f"{A3}.C01"], "deducing the graph of a derivative"),
    ([f"{A3}.C03"], "chain, product or quotient rule"),
    ([f"{A3}.C04"], "tangent or normal line"),
    ([f"{A3}.C05"], "average rate of change versus instantaneous rate"),
    ([f"{A3}.C07"], "trapezium or rectangle approximation to an integral"),
    ([f"{A3}.C09"], "properties of definite integrals"),
    ([f"{A4}.C05"], "binomial probability"),
    ([f"{A4}.C07", f"{A4}.C04"], "discrete distribution: mean or variance"),
    ([f"{A4}.C12", f"{A4}.C14"], "normal distribution probability or quantile"),
    ([f"{A4}.C11"], "mean or median of a continuous random variable"),
    ([f"{A4}.C21"], "standard deviation of a sample proportion"),
    ([f"{A4}.C22"], "confidence interval interpretation or margin of error"),
]
EXAM2_ER = [
    ("B1", 10, [f"{A1}.C01", f"{A1}.C04", f"{A3}.C04", f"{A2}.C02"], "standard", "function analysis: features, inverse, tangent"),
    ("B2", 11, [f"{A1}.C06", f"{A1}.C02", f"{A3}.C05"], "standard", "circular-function model of a real periodic phenomenon"),
    ("B3", 12, [f"{A4}.C05", f"{A4}.C18", f"{A4}.C20", f"{A4}.C22"], "discriminating", "binomial model, sample proportions and a confidence interval"),
    ("B4", 13, [f"{A3}.C05", f"{A3}.C10", f"{A1}.C06"], "discriminating", "optimisation and accumulated change in a modelled context"),
    ("B5", 14, [f"{A4}.C09", f"{A4}.C11", f"{A4}.C12", f"{A1}.C05"], "discriminating",
     "continuous random variable with a parameter, linked to a normal model; multi-step reasoning"),
]


def blueprint(exam_no: int) -> dict:
    if exam_no == 1:
        slots = [Slot(f"E1-Q{n}", kind, m, "free", nodes, diff, emph) for n, kind, m, nodes, diff, emph in EXAM1]
        return {"exam": 1, "marks": 40, "minutes": 60, "reading": 15, "technology": "free", "slots": slots}
    slots = [Slot(f"E2-A{i + 1}", "multiple_choice", 1, "cas", nodes, "standard" if i % 3 else "discriminating", emph)
             for i, (nodes, emph) in enumerate(MC_TOPICS)]
    slots += [Slot(f"E2-{n}", "extended_response", m, "cas", nodes, diff, emph) for n, m, nodes, diff, emph in EXAM2_ER]
    return {"exam": 2, "marks": 80, "minutes": 120, "reading": 15, "technology": "cas", "slots": slots}


def summary(item: dict) -> str:
    d = item["design"]
    return f"{', '.join(d['mathematical_objects'])[:120]}; tasks {' -> '.join(p['task_type'] for p in item['parts'])}"


def build(out: Path, exam_no: int, max_usd: float, slot_tries: int = 3) -> dict:
    from olympus_platform.learner.importers import curriculum_nodes

    out.mkdir(parents=True, exist_ok=True)
    nodes = {n.id: n.name for n in curriculum_nodes()}
    gw = Gateway(out / "ledger.sqlite", providers=live_providers())
    bp = blueprint(exam_no)
    state_path = out / "exam.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"exam": exam_no, "slots": {}}
    for slot in bp["slots"]:
        st = state["slots"].setdefault(slot.id, {"runs": []})
        if st.get("final", {}).get("status") in ("ACCEPTED", "TEACHER_REVIEW_PARTS"):
            continue
        while len(st["runs"]) < slot_tries:
            if spent(gw) >= max_usd:
                state["stopped"] = f"budget {max_usd} reached at {spent(gw)}"
                state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
                return state
            slot.avoid = [summary(s["final"]["item"]) for s in state["slots"].values()
                          if s.get("final", {}).get("status") in ("ACCEPTED", "TEACHER_REVIEW_PARTS")][-12:]
            rec = produce(gw, slot, nodes, out / "slots" / slot.id)
            st["runs"].append({"status": rec.get("status"), "id": rec.get("id"), "cost": rec.get("cost")})
            if rec.get("status") in ("ACCEPTED", "TEACHER_REVIEW_PARTS"):
                st["final"] = rec
                break
            st["last_rejected"] = rec
        print(slot.id, st.get("final", {}).get("status", "UNFILLED"), "spent", spent(gw), flush=True)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    filled = [s for s in bp["slots"] if state["slots"][s.id].get("final")]
    state.pop("stopped", None)
    state["complete"] = len(filled) == len(bp["slots"])
    state["marks_filled"] = sum(s.marks for s in filled)
    state["spent_usd"] = spent(gw)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return state


def recheck_slot(out: Path, exam_no: int, slot_id: str, ids: list[str], max_usd: float) -> dict:
    """Judge stored attempts of an unfilled slot again, in the given order; the first that passes fills the slot."""
    gw = Gateway(out / "ledger.sqlite", providers=live_providers())
    slot = next(s for s in blueprint(exam_no)["slots"] if s.id == slot_id)
    state_path = out / "exam.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    st = state["slots"][slot_id]
    if st.get("final"):
        raise ValueError(f"{slot_id} is already filled")
    lines = (out / "slots" / slot_id / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
    stored = {r["id"]: r for r in map(json.loads, lines)}
    for i in ids:
        if spent(gw) >= max_usd:
            break
        rec = recheck(gw, slot, stored[i], out / "slots" / slot_id)
        st.setdefault("rechecks", []).append({"status": rec["status"], "id": rec["id"], "recheck_of": i, "cost": rec["cost"]})
        print(i, rec["status"], rec.get("findings", []), "spent", spent(gw), flush=True)
        if rec["status"] in ("ACCEPTED", "TEACHER_REVIEW_PARTS"):
            st["final"] = rec
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        if st.get("final"):
            break
    return st


def paper(out: Path) -> dict:
    """exam.json -> the press format (sections in blueprint order). Refuses an incomplete examination."""
    state = json.loads((out / "exam.json").read_text(encoding="utf-8"))
    n = state["exam"]
    bp = blueprint(n)
    missing = [s.id for s in bp["slots"] if not state["slots"].get(s.id, {}).get("final")]
    if missing:
        raise ValueError(f"examination incomplete, unfilled slots: {missing}")
    recs = {s.id: state["slots"][s.id]["final"] for s in bp["slots"]}
    if n == 1:
        sections = [{"name": "Questions", "prefix": "", "items": [recs[s.id] for s in bp["slots"]],
                     "instructions": "Answer all questions in the spaces provided. Working must be shown where more than one mark is available."}]
        meta = {"minutes": 60, "reading": 15, "technology": "free", "mc_sheet": 0}
    else:
        mc = [recs[s.id] for s in bp["slots"] if s.kind == "multiple_choice"]
        er = [recs[s.id] for s in bp["slots"] if s.kind != "multiple_choice"]
        sections = [{"name": "Section A — Multiple choice", "prefix": "", "items": mc,
                     "instructions": "Answer all questions on the answer sheet. Choose the response that is correct for the question. "
                                     "A correct answer scores 1; an incorrect answer scores 0. No marks are given for more than one answer."},
                    {"name": "Section B — Extended response", "prefix": "", "items": er,
                     "instructions": "Answer all questions in the spaces provided. Unless otherwise specified, an exact answer is required. "
                                     "In questions where more than one mark is available, appropriate working must be shown."}]
        meta = {"minutes": 120, "reading": 15, "technology": "cas", "mc_sheet": len(mc)}
    return {"paper_id": f"MM-E{n}-{state['slots'][bp['slots'][0].id]['final']['id'][-6:]}",
            "title": f"Examination {n} (original)", "file_stem": f"olympus-methods-exam{n}",
            "marks": sum(s.marks for s in bp["slots"]), "sections": sections, **meta}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--exam", type=int, choices=(1, 2), required=True)
    ap.add_argument("--max-usd", type=float, default=2.0)
    ap.add_argument("--slot-tries", type=int, default=3)
    ap.add_argument("--press", action="store_true", help="typeset a complete examination (no model calls)")
    ap.add_argument("--recheck", metavar="SLOT:ID,ID", help="judge stored attempts of an unfilled slot again after a verifier fix")
    a = ap.parse_args()
    if a.recheck:
        slot_id, ids = a.recheck.split(":")
        recheck_slot(Path(a.out), a.exam, slot_id, ids.split(","), a.max_usd)
        return
    if a.press:
        from olympus_platform.authoring.render import press

        ex = paper(Path(a.out))
        print(json.dumps(press(ex, Path(a.out) / "press")))
        return
    st = build(Path(a.out), a.exam, a.max_usd, a.slot_tries)
    print(json.dumps({k: st.get(k) for k in ("complete", "marks_filled", "spent_usd", "stopped")}))


if __name__ == "__main__":
    main()
