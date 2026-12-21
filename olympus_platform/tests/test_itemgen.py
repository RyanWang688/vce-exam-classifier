import tempfile
import unittest
from pathlib import Path

from olympus_platform.itemgen import generator as G
from olympus_platform.itemgen import service as S
from olympus_platform.learner.store import Actor, Store
from olympus_platform.solver.adjudicate import student_view

SYS = Actor("system", "system", "s1")


class Generator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qs, cls.rep = G.generate("P", count=12, seed=3)

    def test_every_kept_item_is_independently_verified(self):
        self.assertEqual(len(self.qs), 12)
        for q in self.qs:
            for p in q.parts:
                self.assertTrue(all(k.verified for k in p.answer_keys if k.role == "final"), p.id)
                self.assertEqual(p.verification, "verified")

    def test_structural_diversity(self):
        self.assertEqual(self.rep["distinct_structures"], len(G.STRUCTURES))
        masked = [G.masked(q.context_text + " " + " ".join(p.text for p in q.parts)) for q in self.qs]
        self.assertEqual(len(set(masked)), len(masked), "no two kept items share a number-masked structure")

    def test_seeds_change_structure_not_only_numbers(self):
        other, _ = G.generate("P", count=6, seed=11)
        a = {r for r in (G.masked(q.context_text) for q in self.qs[:6])}
        b = {r for r in (G.masked(q.context_text) for q in other)}
        self.assertLess(len(a & b), 6)

    def test_avoids_existing_structures(self):
        texts = [q.context_text + " " + " ".join(p.text for p in q.parts) for q in self.qs]
        again, _rep = G.generate("P2", count=3, seed=3, avoid_texts=texts)
        new = {G.masked(q.context_text + " " + " ".join(p.text for p in q.parts)) for q in again}
        self.assertFalse(new & {G.masked(t) for t in texts})

    def test_rejections_are_kept_with_reasons(self):
        self.assertTrue(all("reason" in r for r in self.rep["rejected"]))

    def test_student_view_has_no_answers(self):
        v = student_view(self.qs[0])
        self.assertNotIn("answer_keys", str(v))
        self.assertNotIn("Result:", str(v))

    def test_difficulty_is_labelled_uncalibrated(self):
        self.assertTrue(all("uncalibrated" in r["difficulty"]["basis"] for r in self.rep["kept"]))


class Service(unittest.TestCase):
    def test_targeted_draft_practice(self):
        with tempfile.TemporaryDirectory() as td:
            s = Store(Path(td) / "l.sqlite")
            s.add_school(SYS, "s1", "S")
            t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
            aid, rep = S.generate_practice(s, t, misconceptions=["domain_restriction_ignored"], count=3, seed=5)
            a, _qs = s.assessment(t, aid)
            self.assertEqual((a.status, a.kind), ("DRAFT", "practice"))
            allowed = set(G.FOR_MISCONCEPTION["domain_restriction_ignored"])
            self.assertTrue({r["signature"].split("/")[0] for r in rep["kept"]} <= allowed)
            none, rep2 = S.generate_practice(s, t, nodes=["VCE.MM.U34.AOS4.C01"], count=2)
            self.assertIsNone(none)
            self.assertIn("no verified structure", rep2["note"])
            with self.assertRaises(PermissionError):
                S.generate_practice(s, SYS, count=1)


if __name__ == "__main__":
    unittest.main()
