import tempfile
import unittest
from pathlib import Path

from olympus_platform.adaptive import service as A
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store

SYS = Actor("system", "system", "s1")
AREAS = {"VCE.MM.U34.AOS1": ["C01", "C02"], "VCE.MM.U34.AOS2": ["C01"], "VCE.MM.U34.AOS3": ["C01", "C02", "C03"],
         "VCE.MM.U34.AOS4": ["C01", "C02"]}


def bank_assessment(aid="BANK1"):
    qs = []
    n = 0
    for area, cs in AREAS.items():
        for c in cs:
            node = f"{area}.{c}"
            for k, diff in enumerate(("short", "standard", "stretch")):
                n += 1
                qid = f"{aid}:Q{n}"
                parts = (M.QuestionPart(id=f"{qid}:a", question_id=qid, marks=2, text=f"Original item {n} part a.",
                                        curriculum_nodes=(node,),
                                        answer_keys=(M.AnswerKey(operation="evaluate", answer=str(n), verified=True),)),)
                qs.append(M.Question(id=qid, assessment_id=aid, number=f"Q{n}", kind="short_answer",
                                     context_text=f"Context {n}.", difficulty_target=diff, parts=parts))
                del k
    a = M.Assessment(id=aid, school_id="s1", title="Bank", subject="MM", kind="exam",
                     total_marks=sum(p.marks for q in qs for p in q.parts), created_by="t1")
    return a, qs


class Adaptive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        s = self.s = Store(Path(self.tmp.name) / "l.sqlite")
        s.add_school(SYS, "s1", "S")
        self.t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
        for sid in ("v1", "v2", "v3"):
            s.add_student(self.t, M.StudentProfile(id=sid, school_id="s1", class_ids=("12A",), display_name=sid.upper(),
                                                   labels={"kind": "virtual"}))
        a, qs = bank_assessment()
        s.add_assessment(self.t, a, qs)
        s.review_assessment(self.t, a.id, "bank reviewed")
        self.bank = qs

    def tearDown(self):
        self.tmp.cleanup()

    def mastery(self, sid, weak_node, strong_nodes=()):
        recs = [M.MasteryEstimate(id=f"{sid}:{weak_node}:1", school_id="s1", student_id=sid, node_id=weak_node, model="t",
                                  estimate=0.2, lower=0.1, upper=0.3, evidence_count=6, weighted_marks=8, level="not_yet")]
        recs += [M.MasteryEstimate(id=f"{sid}:{n}:1", school_id="s1", student_id=sid, node_id=n, model="t", estimate=0.9,
                                   lower=0.8, upper=0.95, evidence_count=6, weighted_marks=8, level="secure") for n in strong_nodes]
        self.s.add_records(SYS, "mastery", recs)

    def test_common_and_personal_blocks(self):
        all_nodes = [f"{a}.{c}" for a, cs in AREAS.items() for c in cs]
        self.mastery("v1", "VCE.MM.U34.AOS3.C02", [n for n in all_nodes if n != "VCE.MM.U34.AOS3.C02"])
        self.mastery("v2", "VCE.MM.U34.AOS4.C01", [n for n in all_nodes if n != "VCE.MM.U34.AOS4.C01"])
        out = {r["student"]: r for r in A.adaptive_quizzes(self.s, self.t, "QZ1", ["v1", "v2"], common_marks=4, personal_marks=4)}
        self.assertEqual(out["v1"]["common_block"], out["v2"]["common_block"])
        a1, q1 = self.s.assessment(self.t, out["v1"]["assessment"])
        a2, q2 = self.s.assessment(self.t, out["v2"]["assessment"])
        self.assertEqual(a1.status, "DRAFT")
        common1 = [a1.source["bank_origin"][q["id"]] for q in q1 if a1.source["blocks"][q["id"]] == "common"]
        common2 = [a2.source["bank_origin"][q["id"]] for q in q2 if a2.source["blocks"][q["id"]] == "common"]
        self.assertEqual(common1, common2)
        pers1 = {a1.source["bank_origin"][q["id"]] for q in q1 if a1.source["blocks"][q["id"]] == "personal"}
        pers2 = {a2.source["bank_origin"][q["id"]] for q in q2 if a2.source["blocks"][q["id"]] == "personal"}
        node = {q.id: q.parts[0].curriculum_nodes[0] for q in self.bank}
        self.assertTrue(all(node[x] == "VCE.MM.U34.AOS3.C02" for x in pers1), pers1)
        self.assertTrue(all(node[x] == "VCE.MM.U34.AOS4.C01" for x in pers2), pers2)
        self.assertFalse(pers1 & pers2)
        self.assertFalse(set(common1) & (pers1 | pers2))
        diffs = {next(q for q in self.bank if q.id == x).difficulty_target for x in pers1}
        self.assertIn("short", diffs, "not_yet node gets easier items first")

    def test_seen_items_excluded_and_generation_requested(self):
        self.mastery("v1", "VCE.MM.U34.AOS2.C01")
        seen, weak_items = set(), {q.id for q in self.bank if q.parts[0].curriculum_nodes[0] == "VCE.MM.U34.AOS2.C01"}
        gen = []
        for rnd in range(3):
            r = A.adaptive_quizzes(self.s, self.t, f"QZ{rnd}", ["v1"], common_marks=0, personal_marks=6)[0]
            gen = [g["node"] for g in r["plan"]["generation_requests"]]
            a, qs = self.s.assessment(self.t, r["assessment"])
            got = set(a.source["bank_origin"].values())
            self.assertFalse(seen & got, "seen items are never re-served")
            seen |= got
            self.s.review_assessment(self.t, a.id, "ok")
            self.s.publish_assessment(self.t, a.id, [p["id"] for q in qs for p in q["parts"]], "teacher checked items")
            self.s.assign(self.t, a.id, ["v1"])
        self.assertTrue(weak_items <= seen)
        self.assertIn("VCE.MM.U34.AOS2.C01", gen, "bank exhausted for the weak node -> generation request")

    def test_diagnostic_covers_every_area(self):
        out = A.diagnostic_quiz(self.s, self.t, "DIAG1", max_marks=16)
        self.assertEqual(len(out["areas"]), 4)
        a, qs = self.s.assessment(self.t, out["assessment"])
        self.assertEqual(a.kind, "diagnostic")
        origin = a.source["bank_origin"]
        areas = {next(q for q in self.bank if q.id == origin[x["id"]]).parts[0].curriculum_nodes[0].rsplit(".", 1)[0] for x in qs}
        self.assertEqual(len(areas), 4)
        self.assertTrue(all(next(q for q in self.bank if q.id == origin[x["id"]]).difficulty_target == "short" for x in qs))

    def test_only_teacher_builds(self):
        with self.assertRaises(PermissionError):
            A.diagnostic_quiz(self.s, SYS, "D")


if __name__ == "__main__":
    unittest.main()
