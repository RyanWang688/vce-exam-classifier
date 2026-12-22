"""Teaching-loop acceptance with three SIMULATED students (protocol-teaching-2026-12-22.json).

python -m olympus_platform.acceptance.teaching_cycle OUT --bank DIR [DIR ...] --exam1 DIR [--cycles 4] [--max-usd 1.6]

Every student, page of handwriting, teacher action and reference mark here is simulated and labelled so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

from olympus_platform.acceptance import sim_students as SS
from olympus_platform.adaptive import builder as B
from olympus_platform.adaptive import service as adaptive
from olympus_platform.authoring.to_platform import assessment_from
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.gateway.tasks import live_providers, run_task, spent
from olympus_platform.grading.answers import parse_answer, same_value
from olympus_platform.handwriting import service as HW
from olympus_platform.handwriting import synth
from olympus_platform.learner import importers
from olympus_platform.learner import models as M
from olympus_platform.learner.store import AccessDenied, Actor, Store
from olympus_platform.mastery import service as mastery
from olympus_platform.mastery import states as KS
from olympus_platform.reports import assessment_report
from olympus_platform.reports import service as reports

SCHOOL = "accept"
HARNESS = 2  # 1: cycles 0-4 of run 3 (MC letter not always written); 2: final answer always written on the page
START = datetime(2027, 2, 1, 9, 0, tzinfo=UTC)
WRITERS = {"A": ("inkfree", False), "B": ("segoeprint", True), "C": ("lucida", False)}
FAMILY = {
    "modelling": "modelling", "concept": "concept", "formula_misuse": "concept", "logic_error": "concept",
    "graph_misread": "concept", "probability_condition": "concept", "incomplete": "incomplete",
    "domain_ignored": "domain", "domain_restriction_ignored": "domain", "domain_omitted": "domain",
    "exact_value_required": "exact", "exact_answer_required": "exact", "units_precision": "exact",
    "sign_error": "algebra", "algebra_error": "algebra", "arithmetic_error": "algebra", "constant_factor_error": "algebra",
    "chain_rule_or_factor_omitted": "algebra", "invalid_step": "algebra",
}
REF_SCHEMA = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
    "part_id": {"type": "string"}, "awarded": {"type": "number"}, "reason": {"type": "string"}},
    "required": ["part_id", "awarded", "reason"], "additionalProperties": False}}}, "required": ["parts"], "additionalProperties": False}
REF_SYSTEM = """You are an experienced VCE Mathematical Methods assessor. Mark each part of this (simulated) student's
work strictly by the marking guide, following VCE practice (method marks for correct working shown, consequential
marks for correct method on an earlier wrong value, no marks for answers outside a stated domain or decimals where an
exact value is required). Return the marks for every part listed."""


def accepted_records(dirs) -> list[dict]:
    best = {}
    for d in dirs:
        for f in sorted(Path(d).rglob("attempts.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r.get("status") in ("ACCEPTED", "TEACHER_REVIEW_PARTS"):
                    best[r["slot"]["id"]] = r
    return [best[k] for k in sorted(best)]


def _norm(s: str) -> str:
    return "".join((s or "").replace("$", "").split()).lower()


def same_final(a: str, b: str) -> bool:
    if _norm(a) == _norm(b):
        return True
    pa, pb = parse_answer(a or ""), parse_answer(b or "")
    if pa is None or pb is None or pa.kind != pb.kind:
        return False
    try:
        dec = min(x for x in (pa.decimals, pb.decimals, 9) if x is not None)
        if pa.kind == "expr":
            return same_value(pa.value, pb.value, dec)
        if pa.kind == "set":  # a set of solutions is order-free: 'x = 0, 2pi/3' is '2pi/3, 0'
            left = list(pb.value)
            if len(pa.value) != len(left):
                return False
            for v in pa.value:
                j = next((i for i, w in enumerate(left) if same_value(v, w, dec)), None)
                if j is None:
                    return False
                left.pop(j)
            return True
        return str(pa.value) == str(pb.value)
    except Exception:  # noqa: BLE001 - an unparsable reading is simply not a match
        return False


class Run:
    def __init__(self, out: Path, max_usd: float):
        self.out, self.max_usd = out, max_usd
        out.mkdir(parents=True, exist_ok=True)
        fresh = not (out / "store.sqlite").exists()
        self.store = Store(out / "store.sqlite")
        self.gw = Gateway(out / "ledger.sqlite", providers=live_providers())
        self.sys = Actor("system", "system", SCHOOL)
        s = self.store
        if fresh:
            s.add_school(self.sys, SCHOOL, "Acceptance school (simulated)")
            s.add_user(self.sys, "t1", SCHOOL, "teacher", ["12M"])
            s.upsert_curriculum(self.sys, importers.curriculum_nodes("MM"))
            for k in SS.PROFILES:
                s.add_student(s.actor("t1"), M.StudentProfile(id=f"S{k}", school_id=SCHOOL, class_ids=("12M",),
                                                              display_name=f"Simulated student {k}",
                                                              labels={"kind": "virtual", "profile": k, "synthetic": "true"}))
                s.add_user(self.sys, f"u{k}", SCHOOL, "student", ["12M"], student_id=f"S{k}")
        self.t = s.actor("t1")
        self.names = {n.id: n.name for n in s.curriculum("MM")}
        self.review_marks = False
        self.state_path = out / "results.json"
        self.R = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {"cycles": {}, "errors": []}

    def save(self):
        self.state_path.write_text(json.dumps(self.R, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    def cost(self) -> float:
        return spent(self.gw, "")

    # ---------------------------------------------------------------- setup
    def publish(self, a, qs, reason):
        self.store.add_assessment(self.t, a, qs)
        self.store.review_assessment(self.t, a.id, "simulated teacher review (acceptance run)")
        unver = [p.id for q in qs for p in q.parts if p.verification != "verified"]
        self.store.publish_assessment(self.t, a.id, acknowledged_unverified=unver, reason=reason if unver else "")

    def setup(self, exam1_dir):
        if self.R.get("setup"):
            return
        e1 = accepted_records([exam1_dir])
        e1.sort(key=lambda r: int(r["slot"]["id"].rsplit("Q", 1)[-1]))
        a, qs = assessment_from([(str(i + 1), r) for i, r in enumerate(e1)], assessment_id="E1", school_id=SCHOOL,
                                title="Mathematical Methods Examination 1 (OLYMPUS original)", created_by="t1", minutes=60,
                                technology="free", source={"slots": [r["id"] for r in e1]})
        self.publish(a, qs, "simulated teacher: AI-generated items, acceptance run only")
        self.R["setup"] = {"exam1_questions": len(qs), "exam1_marks": a.total_marks}
        self.save()

    def setup_bank(self, bank_dirs, exam1_dir):
        """The original item bank is loaded when the first adaptive cycle is built (generation runs may still be adding)."""
        if self.R.get("bank"):
            return
        e1_ids = {r["slot"]["id"] for r in accepted_records([exam1_dir])}
        bank = [r for r in accepted_records(bank_dirs) if r["slot"]["id"] not in e1_ids]
        b, bqs = assessment_from([(str(i + 1), r) for i, r in enumerate(bank)], assessment_id="BANK", school_id=SCHOOL,
                                 title="OLYMPUS original item bank", created_by="t1", minutes=None, technology="cas",
                                 kind="practice", source={"slots": [r["id"] for r in bank]})
        self.publish(b, bqs, "simulated teacher: AI-generated items, acceptance run only")
        self.R["bank"] = {"questions": len(bqs), "marks": b.total_marks, "slots": [r["id"] for r in bank]}
        self.save()

    # ---------------------------------------------------------------- one student sits one paper
    def sit(self, cycle: int, sid: str, aid: str, when: datetime) -> dict:
        k = sid[1]
        s = self.store
        a = next(x for x in s.assessments_internal(SCHOOL, statuses=("PUBLISHED",)) if x.id == aid)
        qs = s.questions_internal(aid)
        t0 = time.time()
        work, _ = SS.simulate(self.gw, k, qs, a.technology or "cas", school_id=SCHOOL)
        look = HW.part_lookup(qs)  # the same label rules the handwriting reader uses
        mc = {HW._norm_q(q.number): q.parts[0].id for q in qs if q.kind == "multiple_choice"}
        truth, entries = {}, []
        for w in work["parts"]:
            qn, pl = HW._norm_q(w["question"]), HW._norm_p(re.sub(r"(?i)^part", "", w["part"]))
            pid = mc.get(qn) or look.get((qn, pl)) or look.get((qn, ""))
            if pid is None:
                self.R.setdefault("unmapped_simulated", []).append({"assessment": aid, "student": sid, "question": w["question"], "part": w["part"]})
                continue
            truth[pid] = w
            if w["blank"]:
                continue
            lines = [(ln["text"], ln["crossed_out"]) for ln in w["lines"]]
            final = f"Answer: {w['final'].strip()}" if qn in mc and len(w["final"].strip()) <= 2 else w["final"]
            if HARNESS >= 2 and not any(not x and HW._norm_p(t) == HW._norm_p(final) for t, x in lines):
                lines.append((final, False))  # the student writes the answer they give
            entries.append({"question": qn, "part": "" if qn in mc else pl, "lines": lines or [(final, False)], "final": final,
                            "box_final": True})
        if not truth:
            raise RuntimeError(f"simulated work for {sid} on {aid} maps to no part: harness defect, sitting not recorded")
        name, photo = WRITERS[k]
        pages = synth.render(entries, title=a.title[:60], student_label=f"Student {k}",
                             writer=synth.Writer(name, int(hashlib.sha256(f"{aid}{sid}".encode()).hexdigest()[:6], 16), photo=photo))
        pdir = self.out / "pages" / f"c{cycle}-{sid}"
        pdir.mkdir(parents=True, exist_ok=True)
        for i, pg in enumerate(pages):
            pg.save(pdir / f"page-{i + 1}.jpg", quality=85)
        files = [("application/pdf", synth.to_pdf(pages))] if len(pages) > 1 else [("image/jpeg", synth.jpeg(pages[0]))]
        up = HW.receive(s, self.sys, student_id=sid, assessment_id=aid, files=files, synthetic=True)
        up = HW.transcribe(s, self.sys, self.gw, up.id)
        g1 = HW.grade_upload(s, self.sys, up.id, self.sys, submitted_at=when.isoformat(), gw=self.gw)
        machine_seconds = round(time.time() - t0, 1)
        # simulated teacher reads the original page for every withheld part and types what is written
        corrected = {}
        for pid in g1["withheld_for_reading"]:
            w = truth.get(pid)
            corrected[pid] = {"final_answer": w["final"] if w else "", "lines": [ln["text"] for ln in (w or {}).get("lines", []) if not ln["crossed_out"]]}
        g2 = None
        if corrected:
            HW.teacher_correct(s, self.t, up.id, corrected, note="simulated teacher reading of the original page")
            g2 = HW.grade_upload(s, self.sys, up.id, self.sys, submitted_at=(when + timedelta(hours=20)).isoformat(), gw=self.gw)
        up = s.upload(self.sys, up.id)
        final_sub = g2["submission"] if g2 else g1["submission"]
        ev = {e.part_id: e for e in s.records(self.sys, "marking_evidence", sid) if e.submission_id == final_sub}
        ev1 = {e.part_id: e for e in s.records(self.sys, "marking_evidence", sid) if e.submission_id == g1["submission"]}
        diags = [d for d in s.records(self.sys, "error_diagnosis", sid) if d.submission_id == final_sub]
        # reference marking on the TRUE text (machine reference)
        todo = []
        for q in qs:
            for p in q.parts:
                w = truth.get(p.id)
                todo.append({"part_id": p.id, "question": q.context_text[:900], "part": p.text, "marks": p.marks,
                             "options": list(q.options), "correct_option": q.mc_key, "marking_guide": [r.description + f" [{r.marks}]" for r in p.rubric],
                             "correct_answer": next((x.answer for x in p.answer_keys if x.role == "final"), ""),
                             "student_work": [] if not w or w["blank"] else [ln["text"] for ln in w["lines"] if not ln["crossed_out"]],
                             "student_final": "" if not w or w["blank"] else w["final"]})
        ref = run_task(self.gw, "reference_marking", school_id=SCHOOL, prompt=json.dumps(todo, ensure_ascii=False), system=REF_SYSTEM,
                       schema=REF_SCHEMA, prompt_version="refmark-v1")
        refm = {r["part_id"]: r for r in ref.data["parts"]}
        trans = {t.part_id: t for t in up.transcription}
        parts = []
        for q in qs:
            for p in q.parts:
                w, e, e1, t = truth.get(p.id), ev.get(p.id), ev1.get(p.id), trans.get(p.id)
                answered = bool(w and not w["blank"])
                parts.append({
                    "part": p.id, "marks": p.marks, "nodes": list(p.curriculum_nodes), "answered": answered,
                    "true_final": w["final"] if w else None, "intended_errors": (w or {}).get("intended_errors", []),
                    "read_final": (t.final_answer if t else None), "read_source": (t.source if t else None),
                    "linked": bool(t) if answered else None,
                    "ocr_ok": (same_final(w["final"], _machine_final(up, p.id)) if answered else None),
                    "withheld": p.id in g1["withheld_for_reading"],
                    "machine_first": e1.awarded if e1 else None, "machine_first_method": e1.method if e1 else None,
                    "final_awarded": e.awarded if e else None, "final_method": e.method if e else None,
                    "step_assist": (e.detail.get("step_assist") or {}).get("applied") if e else None,
                    "reference": refm.get(p.id, {}).get("awarded"), "reference_reason": refm.get(p.id, {}).get("reason", "")[:300],
                    "diagnoses": [d.category for d in diags if d.part_id == p.id]})
        rep = assessment_report.build(qs, next(x for x in s.records(self.sys, "submission", sid) if x.id == final_sub),
                                      list(ev.values()), diags, self.names, upload=up)
        (self.out / "reports").mkdir(exist_ok=True)
        (self.out / "reports" / f"c{cycle}-{sid}-assessment.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
        return {"student": sid, "assessment": aid, "pages": len(pages), "upload": up.id, "first_grading": g1, "teacher_regrade": g2,
                "seconds_machine": machine_seconds, "reference_ledger": ref.ledger_id, "parts": parts}

    # ---------------------------------------------------------------- simulated teacher review of machine marks
    def teacher_review(self, c: int):
        """The (simulated) teacher reviews every machine mark of a cycle: confirm when it is within half a mark of the
        reference, otherwise override with the reference mark. The reference is a model's marking of the true text,
        standing in for the teacher's judgement (labelled; not a human)."""
        rec = self.R["cycles"][str(c)]
        if rec.get("teacher_review"):
            return
        out = {"confirmed": 0, "overridden": 0, "skipped": 0, "note": "simulated teacher; reference = model marking of the true text"}
        for sid, st in rec["sittings"].items():
            final_sub = (st["teacher_regrade"] or st["first_grading"])["submission"]
            ref = {p["part"]: p["reference"] for p in st["parts"]}
            for e in self.store.records(self.sys, "marking_evidence", sid):
                if e.submission_id != final_sub or e.status != "PROVISIONAL" or ref.get(e.part_id) is None:
                    out["skipped"] += e.submission_id == final_sub
                    continue
                r = max(0.0, min(float(e.available), float(ref[e.part_id])))
                if e.method not in ("abstained",) and abs(e.awarded - r) <= 0.5:
                    self.store.teacher_decide(self.t, "marking_evidence", e.id, "TEACHER_CONFIRMED", "simulated teacher review")
                    out["confirmed"] += 1
                else:
                    self.store.teacher_decide(self.t, "marking_evidence", e.id, "TEACHER_OVERRIDDEN", "simulated teacher review",
                                              update={"awarded": r})
                    out["overridden"] += 1
        rec["teacher_review"] = out
        self.save()

    def states_now(self, when: datetime, label: str):
        out = {}
        for k in SS.PROFILES:
            sid = f"S{k}"
            mastery.recompute(self.store, self.sys, sid, now=when)
            out[sid] = self.states(sid, when)
        self.R.setdefault("state_snapshots", {})[label] = out
        self.save()

    # ---------------------------------------------------------------- after a sitting: mastery, states, reports
    def update_models(self, cycle: int, when: datetime, period: str):
        out = {}
        for k in SS.PROFILES:
            sid = f"S{k}"
            mastery.recompute(self.store, self.sys, sid, now=when + timedelta(days=1))
            out[sid] = self.states(sid, when + timedelta(days=1))
            rep = reports.build_report(self.store, self.sys, sid, period, end=when + timedelta(days=1, hours=12))
            (self.out / "reports" / f"c{cycle}-{sid}-{period}.json").write_text(json.dumps(rep.body, indent=1, ensure_ascii=False, default=str),
                                                                               encoding="utf-8")
        return out

    def structure_map(self, sid):
        m = {}
        for sub in self.store.records(self.sys, "submission", sid):
            for q in self.store.questions_internal(sub.assessment_id):
                key = B.structure_key(q)
                for p in q.parts:
                    m[p.id] = key
        return m

    def states(self, sid, now):
        items = mastery.items_for(self.store, self.sys, sid)
        return KS.node_states(items, self.structure_map(sid), now)

    # ---------------------------------------------------------------- one cycle
    def cycle(self, c: int, period: str, n_common: int, n_personal: int):
        key = str(c)
        if self.R["cycles"].get(key, {}).get("done"):
            return
        when = START + timedelta(days=7 * c)
        rec = self.R["cycles"].setdefault(key, {"period": period, "date": when.date().isoformat(), "sittings": {}})
        s = self.store
        sids = [f"S{k}" for k in SS.PROFILES]
        if c == 0:
            aids = {sid: "E1" for sid in sids}
            if not rec.get("assigned"):
                s.assign(self.t, "E1", sids)
            rec["plan"] = {"note": "full Exam 1 for the whole class (diagnostic baseline)"}
        else:
            aids = rec.get("assessments")
            if not aids:
                aids, rec["plan"] = self.build(c, period, n_common, n_personal, when)
                rec["assessments"] = aids
        rec["assigned"] = True
        self.save()
        for sid in sids:
            if sid in rec["sittings"]:
                continue
            if self.cost() > self.max_usd:
                raise RuntimeError(f"budget cap {self.max_usd} reached")
            rec["sittings"][sid] = self.sit(c, sid, aids[sid], when + timedelta(hours=sids.index(sid)))
            self.save()
        if self.review_marks:
            self.teacher_review(c)
        rec["states"] = self.update_models(c, when, period)
        rec["isolation"] = self.isolation(aids if c else None)
        rec["done"] = True
        rec["cost_after"] = self.cost()
        self.save()

    def build(self, c, period, n_common, n_personal, when):
        s, sids = self.store, [f"S{k}" for k in SS.PROFILES]
        bank = adaptive.bank(s, SCHOOL)
        st = {sid: self.states(sid, when) for sid in sids}
        cls = {}
        for m in st.values():
            for n, x in m.items():
                if x["estimate"] is not None:
                    cls.setdefault(n, []).append(x["estimate"])
        cls = {n: {"estimate": sum(v) / len(v)} for n, v in cls.items()}
        seen = {sid: adaptive.seen(s, self.t, sid) for sid in sids}
        byid = {q.id: q for q in bank}
        chapter = sorted({n for q in bank for p in q.parts for n in p.curriculum_nodes})
        plan = B.Plan(period=period, chapter_nodes=chapter, n_common=n_common, n_personal=n_personal, seed=f"cycle{c}")
        common = B.choose_common(bank, plan, cls, set().union(*seen.values()))
        picks, info = {}, {}
        for sid in sids:
            diag_cats = [d.category for d in s.records(self.sys, "error_diagnosis", sid) if d.status != "REJECTED"]
            targets = B.targets_for(st[sid], diag_cats, plan, sid)
            seen_struct = {B.structure_key(byid[x]) for x in seen[sid] if x in byid} | {B.structure_key(q) for q in s.questions_internal("E1")}
            chosen, gaps = B.choose_personal(bank, targets, seen_struct, seen[sid] | {q.id for q in common}, n_personal)
            picks[sid] = chosen
            info[sid] = {"targets": targets[:6], "chosen": [{"bank": q.id, "target": t} for q, t in chosen],
                         "unfilled_targets": gaps[:6], "new_structure": [B.structure_key(q) not in seen_struct for q, _ in chosen]}
        built = B.assemble(quiz_id=f"C{c}", school_id=SCHOOL, created_by="t1", plan=plan, common=common, personal_by_student=picks)
        aids = {}
        for sid, a, qs in built:
            qs = [q.model_copy(update={"number": str(i + 1)}) for i, q in enumerate(qs)]
            self.publish(a, qs, "simulated teacher: adaptive assessment, acceptance run only")
            s.assign(self.t, a.id, [sid])
            aids[sid] = a.id
        return aids, {"common": [q.id for q in common], "students": info}

    def isolation(self, aids):
        checks = []
        for k in SS.PROFILES:
            me = self.store.actor(f"u{k}")
            for other in SS.PROFILES:
                if other == k:
                    continue
                try:
                    self.store.records(me, "marking_evidence", f"S{other}")
                    checks.append({"check": f"S{k} reads S{other}", "ok": False})
                except (AccessDenied, PermissionError):
                    checks.append({"check": f"S{k} reads S{other}", "ok": True})
        if aids:
            blocks = {self.store_assessment(a).source.get("common_block") for a in aids.values()}
            checks.append({"check": "one common block for the class", "ok": len(blocks) == 1})
        return checks

    def store_assessment(self, aid):
        return next(x for x in self.store.assessments_internal(SCHOOL, statuses=("PUBLISHED",)) if x.id == aid)


def _machine_final(up: M.HandwrittenUpload, pid: str) -> str:
    """The machine's own reading of a part, even if a teacher corrected it later (history keeps the replaced version)."""
    for t in up.transcription:
        if t.part_id == pid and t.source == "machine":
            return t.final_answer
    for h in up.history:
        for t in h.get("transcription", []):
            if t.get("part_id") == pid and t.get("source", "machine") == "machine":
                return t.get("final_answer", "")
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--bank", nargs="+", default=[])
    ap.add_argument("--exam1", required=True)
    ap.add_argument("--cycles", type=int, default=4)
    ap.add_argument("--max-usd", type=float, default=1.6)
    ap.add_argument("--common", type=int, default=1)
    ap.add_argument("--personal", type=int, default=1)
    ap.add_argument("--teacher-review", action="store_true",
                    help="simulated teacher reviews machine marks: done cycles are reviewed once, new cycles before the model update")
    a = ap.parse_args()
    run = Run(Path(a.out), a.max_usd)
    if a.teacher_review:
        done = sorted(int(k) for k, v in run.R["cycles"].items() if v.get("done"))
        todo = [c for c in done if not run.R["cycles"][str(c)].get("teacher_review")]
        for c in todo:
            run.teacher_review(c)
        if todo:
            run.states_now(START + timedelta(days=7 * max(done) + 1), f"after_review_of_cycles_{todo[0]}-{todo[-1]}")
        run.review_marks = True
    try:
        run.setup(a.exam1)
        run.cycle(0, "assessment", 0, 0)
        if a.cycles:
            run.setup_bank(a.bank, a.exam1)
        for c in range(1, a.cycles + 1):
            run.cycle(c, "monthly" if c == a.cycles else "weekly", a.common, a.personal)
    except Exception as e:
        run.R["errors"].append({"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-3000:]})
        run.save()
        raise
    finally:
        print(json.dumps({"cost": run.cost(), "cycles_done": [k for k, v in run.R["cycles"].items() if v.get("done")]}))


if __name__ == "__main__":
    main()
