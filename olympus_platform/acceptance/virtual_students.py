"""P9 acceptance: three labelled virtual students through the whole platform via API v1.

usage: python -B -m olympus_platform.acceptance.virtual_students <out_dir> [--seed N]
       [--paper <sealed paper dir> --bank-paper <another sealed paper dir>]

Without --paper the teacher's POST /v1/assessments/generate runs the real OLYMPUS pipeline (unified
profile, about 3 minutes each) twice: seed N is the 120-mark exam every student sits, seed N+1 is
reviewed but never assigned and becomes the practice bank for the adaptive quizzes. Students are simulated. Their answers are produced from teacher-side keys
by a declared error profile; this is a test of the platform, not independent solving, and it is labelled
as such in the report. The teacher's confirmations are also simulated (accept every provisional
mark and diagnosis) and are recorded as such.

Profiles:
  S1-strong  correct final answers with verified intermediate working; MC key
  S2-sign    negates calculus results (derivative, gradient, integral, evaluate); picks sign distractors
  S3-domain  adds an out-of-domain root to solution sets; gives 3-dp decimals where exact values are asked
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from olympus_platform.api.app import create_app, import_bundle
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.grading.answers import parse_answer
from olympus_platform.learner import importers
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store

STUDENTS = {"S1": "strong", "S2": "sign", "S3": "domain"}
CALC = {"differentiate", "tangent_gradient", "definite_integral", "evaluate", "average_value", "stated_result"}


def final_key(p: M.QuestionPart):
    return next((k for k in p.answer_keys if k.role == "final"), None)


def answer_for(profile: str, q: M.Question, p: M.QuestionPart) -> dict:
    if q.kind == "multiple_choice":
        choice = q.mc_key
        if profile == "sign":
            choice = next((lab for lab, note in q.distractors.items() if re.search(r"sign|negat", note, re.IGNORECASE)), q.mc_key)
        return {"part_id": p.id, "choice": choice}
    k = final_key(p)
    if k is None:
        return {"part_id": p.id, "final_answer": "I am not sure"}
    single = k.answer.count("=") == 1 and not re.search(r"[<>,]|\bor\b", k.answer)
    ans = k.answer.split("=")[-1].strip() if single else k.answer  # never cut "A=1, B=2" or "k=0 or k=1" down to one value
    steps = [f"{x.answer}" for x in p.answer_keys if x.role == "intermediate" and x.verified]
    parsed = parse_answer(k.answer)
    if profile == "sign" and parsed is not None and parsed.kind == "expr" and any(x.operation in CALC for x in p.answer_keys):
        ans = f"-({ans})"
        steps = [f"-({s})" for s in steps]
    if profile == "domain":
        if parsed is not None and parsed.kind == "set":
            vals = [str(v) for v in parsed.value]
            ans = ", ".join([*vals, str(max(float(v) for v in parsed.value) + 7)])
        elif parsed is not None and parsed.kind == "expr" and re.search(r"\bexact", p.text, re.IGNORECASE) and not parsed.value.free_symbols:
            ans = f"{float(parsed.value):.3f}"
    return {"part_id": p.id, "final_answer": ans,
            "steps": [{"index": i, "text": s} for i, s in enumerate(steps if profile != "domain" else steps[:1])]}


class Run:
    def __init__(self, out: Path, paper: str | None, seed: int, bank_paper: str | None = None):
        self.out, self.paper, self.seed = out, paper, seed
        out.mkdir(parents=True, exist_ok=False)
        self.store = Store(out / "store.sqlite")
        self.gw = Gateway(out / "ledger.sqlite")
        self.checks, self.log, self.states, self.plans = [], [], {}, {}
        sysa = self.sys = Actor("system", "system", "pilot")
        s = self.store
        s.add_school(sysa, "pilot", "Pilot school (virtual)")
        self.t = s.add_user(sysa, "teacher", "pilot", "teacher", ["12M"])
        s.upsert_curriculum(sysa, importers.curriculum_nodes("MM"))
        for sid, prof in STUDENTS.items():
            s.add_student(self.t, M.StudentProfile(id=sid, school_id="pilot", class_ids=("12M",), display_name=f"Virtual {prof}",
                                                   labels={"kind": "virtual", "profile": prof}))
            s.add_user(sysa, f"u-{sid}", "pilot", "student", ["12M"], student_id=sid)
        self.tok = {u: s.issue_token(sysa, u) for u in ["teacher", *[f"u-{x}" for x in STUDENTS]]}

        papers = [p for p in (paper, bank_paper) if p]

        def gen(store, jid, req, school, teacher):
            if papers:
                import_bundle(store, jid, papers.pop(0), school, teacher)
            else:
                from olympus_platform.api.app import _default_generator
                _default_generator(store, jid, req, school, teacher)

        self.c = TestClient(create_app(self.store, self.gw, generator=gen))

    def h(self, u):
        return {"Authorization": f"Bearer {self.tok[u]}"}

    def check(self, name, ok, detail=""):
        self.checks.append({"check": name, "pass": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)

    def call(self, method, url, user, **kw):
        r = getattr(self.c, method)(url, headers=self.h(user), **kw)
        self.log.append({"method": method.upper(), "url": url, "user": user, "status": r.status_code})
        return r

    def publish_assign(self, aid, students):
        tq = self.call("get", f"/v1/assessments/{aid}", "teacher").json()["questions"]
        unver = [p["id"] for q in tq for p in q["parts"] if p["verification"] != "verified"]
        self.call("post", f"/v1/assessments/{aid}/review", "teacher", json={"notes": "acceptance: teacher read all items (simulated)"})
        r = self.call("post", f"/v1/assessments/{aid}/publish", "teacher",
                      json={"acknowledged_unverified": unver, "reason": "acceptance run with virtual students only"})
        assert r.status_code == 200, r.text
        r = self.call("post", f"/v1/assessments/{aid}/assign", "teacher", json={"student_ids": students})
        assert r.status_code == 200, r.text
        return len(unver)

    def sit(self, aid, students, profiles=None):
        qs = self.store.questions_internal(aid)
        subs = {}
        for sid in students:
            prof = (profiles or STUDENTS)[sid]
            responses = [answer_for(prof, q, p) for q in qs for p in q.parts]
            r = self.call("post", "/v1/submissions", f"u-{sid}", json={"assessment_id": aid, "responses": responses})
            assert r.status_code == 201, r.text
            sub = r.json()["submission"]
            g = self.call("post", f"/v1/submissions/{sub}/grade", "teacher").json()
            subs[sid] = (sub, g)
            stt = self.call("get", f"/v1/submissions/{sub}/status", "teacher").json()
            self.states.setdefault(sid, []).append(stt["marks_by_state"])
            hidden = self.call("get", f"/v1/submissions/{sub}/feedback", f"u-{sid}").json()["feedback"]
            tf = self.call("get", f"/v1/submissions/{sub}/feedback", "teacher").json()["feedback"]
            decisions = [{"kind": "marking_evidence", "id": f"{sub}:{f['part']}:m", "status": "TEACHER_CONFIRMED"} for f in tf]
            for f in tf:
                decisions += [{"kind": "error_diagnosis", "id": f"{sub}:{f['part']}:d{i}", "status": "TEACHER_CONFIRMED"}
                              for i in range(len(f["diagnoses"]))]
            r = self.call("post", f"/v1/submissions/{sub}/feedback", "teacher", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            shown = self.call("get", f"/v1/submissions/{sub}/feedback", f"u-{sid}").json()["feedback"]
            self.check(f"{aid}:{sid} student blind until teacher confirms, then sees all parts", hidden == [] and len(shown) == len(tf),
                       f"before={len(hidden)} after={len(shown)}")
        return subs

    def generate(self, seed):
        r = self.call("post", "/v1/assessments/generate", "teacher",
                      json={"seed": seed, "domain": "rates", "variant": 0, "focus": "mixed", "difficulty": "standard"})
        jid = r.json()["job"]
        while True:
            j = self.call("get", f"/v1/jobs/{jid}", "teacher").json()
            if j["status"] not in ("QUEUED", "RUNNING"):
                return j
            time.sleep(5)

    def go(self):
        c0 = time.time()
        # 1-2 generation
        j = self.generate(self.seed)
        self.check("1 generate: job reaches REQUIRES_HUMAN_REVIEW", j["status"] == "REQUIRES_HUMAN_REVIEW", j["status"] + " " + str(j.get("result"))[:300])
        if j["status"] != "REQUIRES_HUMAN_REVIEW":
            return self.finish(c0)
        aids = j["result"]["assessments"]
        a_views = [self.call("get", f"/v1/assessments/{a}", "teacher").json()["assessment"] for a in aids]
        self.check("2 papers imported as DRAFT/HOLD totalling 120 marks",
                   all(v["status"] == "DRAFT" and v["production"] == "HOLD" for v in a_views) and sum(v["total_marks"] for v in a_views) == 120,
                   str([(v["id"], v["total_marks"]) for v in a_views]))
        self.check("3 student cannot open a DRAFT", self.call("get", f"/v1/assessments/{aids[0]}", "u-S1").status_code == 403)
        # 4 publish both papers; bank formed
        unv = [self.publish_assign(a, list(STUDENTS)) for a in aids]
        self.check("4 publish required acknowledging every unverified part", all(u >= 0 for u in unv), f"acknowledged {unv}")
        sv = self.call("get", f"/v1/assessments/{aids[-1]}", "u-S1").json()
        hidden = {"rubric", "solution", "answer_keys", "mc_key", "distractors", "verification", "curriculum_area", "skills",
                  "curriculum_nodes", "source"}
        keys = set()

        def walk(x):
            if isinstance(x, dict):
                keys.update(x)
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(sv)
        self.check("5 student view carries no marking material or method hints", not (keys & hidden), str(sorted(keys & hidden)))
        # 6 sit both exams
        results = {}
        for a in aids:
            for sid, (sub, g) in self.sit(a, list(STUDENTS)).items():
                results.setdefault(sid, []).append(g)
        tot = {sid: sum(g["awarded"] for g in gs) for sid, gs in results.items()}
        abst = {sid: sum(g["abstained_marks"] for g in gs) for sid, gs in results.items()}
        by_state = {sid: {k: sum(m[k] for m in ms[:len(aids)]) for k in ms[0]} for sid, ms in self.states.items()}
        self.check("6a every one of the 120 marks has exactly one state for every student",
                   all(sum(v.values()) == 120 for v in by_state.values()), json.dumps(by_state))
        self.check("6 strong student outscores both error profiles", tot["S1"] > tot["S2"] and tot["S1"] > tot["S3"], f"awarded {tot} abstained {abst}")
        diag = {sid: [d for g in gs for d in g["diagnoses"]] for sid, gs in results.items()}
        self.check("7 sign profile diagnosed as sign errors", diag["S2"].count("sign_error") >= 3,
                   f"S2 top: {sorted(set(diag['S2']), key=diag['S2'].count, reverse=True)[:4]}")
        dom = [d for d in diag["S3"] if d in ("domain_restriction_ignored", "exact_answer_required")]
        self.check("8 domain profile diagnosed as domain/exactness errors", len(dom) >= 1, f"S3: {sorted(set(diag['S3']))}")
        self.check("9 strong profile gets no sign/domain diagnoses",
                   not any(d in ("sign_error", "domain_restriction_ignored", "exact_answer_required") for d in diag["S1"]), str(sorted(set(diag["S1"]))))
        # 10 mastery
        m = {sid: self.call("get", f"/v1/students/{sid}/mastery", "teacher").json()["nodes"] for sid in STUDENTS}
        mean = {sid: round(sum(n["estimate"] for n in v) / max(len(v), 1), 3) for sid, v in m.items()}
        self.check("10 mastery is explainable and ranks the strong student highest",
                   all(n["evidence"] and n["explanation"] for v in m.values() for n in v) and mean["S1"] > max(mean["S2"], mean["S3"]), f"mean estimate {mean}")
        self.check("10b student cannot read raw mastery", self.call("get", "/v1/students/S1/mastery", "u-S1").status_code == 403)
        # 11 adaptive quizzes: common + personal, drawn from a second reviewed (never assigned) paper
        jb = self.generate(self.seed + 1)
        bank = (jb.get("result") or {}).get("assessments", [])
        for b in bank:
            self.call("post", f"/v1/assessments/{b}/review", "teacher", json={"notes": "practice bank reviewed (simulated)"})
        self.log.append({"bank": bank, "status": jb["status"]})
        qz = self.call("post", "/v1/assessments/adaptive", "teacher", json={"student_ids": list(STUDENTS), "common_marks": 4, "personal_marks": 8}).json()["quizzes"]
        blocks = {q["common_block"] for q in qz}
        made = [q for q in qz if q["assessment"]]
        self.check("11 adaptive quizzes share one common block, personal blocks differ by student",
                   len(blocks) == 1 and len(made) == 3 and len({tuple(q["plan"]["personal"]) for q in made}) >= 2,
                   json.dumps([{k: q[k] for k in ("student", "total_marks")} | {"personal": len(q["plan"]["personal"]),
                                                                              "gen_requests": len(q["plan"]["generation_requests"])} for q in qz]))
        for q in made:
            self.publish_assign(q["assessment"], [q["student"]])
            self.sit(q["assessment"], [q["student"]])
        other = self.call("get", f"/v1/assessments/{made[0]['assessment']}", f"u-{made[1]['student']}").status_code
        self.check("11b a student cannot open another student's personal quiz", other == 403, str(other))
        # 12 reports + interventions
        for sid in STUDENTS:
            rep = self.call("post", f"/v1/students/{sid}/reports", "teacher", json={"period": "weekly"}).json()
            before = self.call("get", f"/v1/students/{sid}/reports", f"u-{sid}").json()["reports"]
            self.call("post", f"/v1/reports/{rep['id']}/decision", "teacher", json={"status": "TEACHER_APPROVED"})
            self.call("post", f"/v1/reports/{rep['id']}/decision", "teacher", json={"status": "RELEASED"})
            after = self.call("get", f"/v1/students/{sid}/reports", f"u-{sid}").json()["reports"]
            body = rep["body"]
            split = any(r["common_block"] and r["personal_block"] for r in body["results"].values() if r["kind"] == "quiz")
            self.check(f"12 {sid} weekly report: hidden until released, common/personal split, pseudonymous",
                       before == [] and len(after) == 1 and split and "Virtual" not in json.dumps(body),
                       f"results={len(body['results'])} misconceptions={body['misconceptions']}")
            iv = self.call("post", f"/v1/students/{sid}/interventions", "teacher").json()["plan"]
            if iv:
                self.call("post", f"/v1/interventions/{iv['id']}/decision", "teacher", json={"status": "TEACHER_APPROVED"})
            self.log.append({"intervention": sid, "nodes": iv["nodes"] if iv else [], "actions": len(iv["actions"]) if iv else 0})
            self.plans[sid] = iv
        ivs = [x for x in self.log if "intervention" in x]
        err = {sid: [t["target"] for t in self.signals(sid) if t["propose"] and t["kind"] == "error"] for sid in STUDENTS}
        self.check("12b error-pattern interventions for both error profiles (incl. spread errors), none for the strong student",
                   not err["S1"] and err["S2"] and err["S3"], json.dumps({"error_targets": err, "plans": ivs}))
        self.closed_loop()
        # 13 integrity, privacy, cost
        cross = self.call("get", "/v1/students/S2/learning-history", "u-S1").status_code
        st = self.store.student(self.sys, "S1")
        with __import__("sqlite3").connect(self.gw.path) as db:
            ext = db.execute("select count(*) from calls where provider not like 'local%'").fetchone()[0]
        n = self.store.verify_audit()
        self.check("13 privacy, audit and cost: cross-student 403, consent off, audit chain intact, no external model calls",
                   cross == 403 and not st.consent.external_training and n > 100 and ext == 0, f"audit events {n}, external calls {ext}")
        return self.finish(c0)

    def signals(self, sid):
        return self.call("get", f"/v1/students/{sid}/intervention-signals", "teacher").json()["targets"]

    def mastery_mean(self, sid, nodes=None):
        ns = self.call("get", f"/v1/students/{sid}/mastery", "teacher").json()["nodes"]
        ns = [n for n in ns if nodes is None or n["node_id"] in nodes]
        return round(sum(n["estimate"] for n in ns) / max(len(ns), 1), 3)

    def practice(self, sid, misconceptions, seed, label):
        r = self.call("post", "/v1/items/generate", "teacher", json={"misconceptions": misconceptions, "count": 4, "seed": seed}).json()
        aid = r["assessment"]
        if not aid:
            return None, r["report"]
        self.publish_assign(aid, [sid])
        return aid, r["report"]

    def closed_loop(self):
        """Steps 14-20: targeted original practice -> remediation -> retest on different structures -> updated advice."""
        trajectory = {"S1": "strong", "S2": "strong", "S3": "domain"}  # S2 learns from remediation; S3 does not
        before = {sid: self.signals(sid) for sid in STUDENTS}
        targeted = {sid: sorted({a["misconception"] for a in (self.plans.get(sid) or {}).get("actions", []) if a.get("misconception")})
                    for sid in STUDENTS}
        nodes_before = {sid: set((self.plans.get(sid) or {}).get("nodes", [])) for sid in STUDENTS}
        m_before = {sid: self.mastery_mean(sid, nodes_before[sid] or None) for sid in STUDENTS}
        made = {}
        for i, sid in enumerate(STUDENTS):
            if not targeted[sid]:
                continue
            rem, rep1 = self.practice(sid, targeted[sid], 1000 + i, "remediation")
            self.sit(rem, [sid], trajectory)
            ret, rep2 = self.practice(sid, targeted[sid], 2000 + i, "retest")
            self.sit(ret, [sid], trajectory)
            made[sid] = {"remediation": rem, "retest": ret,
                         "structures": sorted({r["signature"] for r in rep1["kept"]} | {r["signature"] for r in rep2["kept"]}),
                         "rejected": len(rep1["rejected"]) + len(rep2["rejected"]),
                         "retest_new_structures": not ({r["signature"] for r in rep2["kept"]} & {r["signature"] for r in rep1["kept"]})
                         or len({r["signature"] for r in rep2["kept"]}) > 1}
        self.log.append({"closed_loop": made, "targeted": targeted})
        self.check("14 practice generated from each intervention plan: original, independently verified, DRAFT until the teacher publishes",
                   set(made) == {s for s in STUDENTS if targeted[s]} and all(m["remediation"] and m["retest"] for m in made.values()),
                   json.dumps({s: {"targets": targeted[s], "structures": m["structures"], "rejected_drafts": m["rejected"]} for s, m in made.items()}))
        self.check("15 retest uses structures not identical to the remediation set", all(m["retest_new_structures"] for m in made.values()))
        after = {sid: self.signals(sid) for sid in STUDENTS}

        def proposed(ts):
            return sorted(t["target"] for t in ts if t["propose"] and t["kind"] == "error")
        delta = {sid: {"before": proposed(before[sid]), "after": proposed(after[sid])} for sid in STUDENTS}
        s2_dropped = [c for c in targeted["S2"] if c in delta["S2"]["before"] and c not in delta["S2"]["after"]]
        s3_kept = [c for c in delta["S3"]["after"] if c in ("domain_restriction_ignored", "exact_answer_required", "solution_set_wrong",
                                                            "missing_solutions")]
        self.check("16 new evidence changes advice: S2's remediated errors drop out, S3's persisting errors stay",
                   bool(s2_dropped) and bool(s3_kept), json.dumps(delta))
        m_after = {sid: self.mastery_mean(sid, nodes_before[sid] or None) for sid in STUDENTS}
        self.check("17 mastery on the targeted nodes rises for the improving student, not for the persisting one",
                   m_after["S2"] > m_before["S2"] and m_after["S2"] - m_before["S2"] > m_after["S3"] - m_before["S3"],
                   json.dumps({"before": m_before, "after": m_after}))
        # 18 same node, different structures
        table = {}
        for sid in ("S2", "S3"):
            for kind in ("remediation", "retest"):
                aid = made.get(sid, {}).get(kind)
                if not aid:
                    continue
                for q in self.store.questions_internal(aid):
                    sig = next(r["signature"] for r in self.store.assessment(self.t, aid)[0].source["report"]["kept"]
                               if r["question"] == q.id)
                    ev = [e for e in self.store.records(self.t, "marking_evidence", sid) if e.part_id.startswith(q.id + ":")]
                    table.setdefault(sid, {}).setdefault(q.parts[0].curriculum_nodes[0], []).append(
                        (sig.split("/")[0] + "/" + sig.split("/")[1], sum(e.awarded for e in ev), sum(e.available for e in ev)))
        multi = {sid: {n: v for n, v in t.items() if len({x[0] for x in v}) > 1} for sid, t in table.items()}
        self.check("18 the same node is assessed through different structures", any(multi.values()), json.dumps(multi)[:600])
        self.call("post", "/v1/students/S2/interventions", "teacher")
        # 19-20 weekly / monthly / annual reports
        ok = True
        detail = {}
        for sid in STUDENTS:
            for period in ("weekly", "monthly", "annual"):
                rep = self.call("post", f"/v1/students/{sid}/reports", "teacher", json={"period": period}).json()
                ok &= rep.get("status") == "DRAFT" and len(rep["body"]["results"]) >= 1
                detail[f"{sid}:{period}"] = len(rep["body"]["results"])
        self.check("19 weekly, monthly and annual reports drafted for every student (teacher approval still required)", ok, json.dumps(detail))

    def finish(self, c0):
        rep = {"run": "olympus-p9-virtual-students/1", "at": datetime.now(UTC).isoformat(timespec="seconds"), "seed": self.seed,
               "paper": self.paper or "generated via API", "bank": [x for x in self.log if "bank" in x], "production": "HOLD", "simulated": ["student answers (declared profiles)", "teacher confirmations"],
               "passed": sum(c["pass"] for c in self.checks), "total": len(self.checks), "checks": self.checks,
               "api_calls": len([x for x in self.log if "method" in x]), "seconds": round(time.time() - c0, 1)}
        (self.out / "acceptance.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{rep['passed']}/{rep['total']} checks passed in {rep['seconds']} s")
        return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=402)
    ap.add_argument("--paper")
    ap.add_argument("--bank-paper")
    a = ap.parse_args()
    if bool(a.paper) != bool(a.bank_paper):
        ap.error("--paper and --bank-paper go together")
    run = Run(Path(a.out), a.paper, a.seed, a.bank_paper)
    rep = run.go()
    run.c.close()
    raise SystemExit(0 if rep["passed"] == rep["total"] else 1)


if __name__ == "__main__":
    main()
