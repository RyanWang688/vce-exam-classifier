"""titan-ki contract tests. Run: python -I -B -m unittest discover -s titan_ki/tests -t .

Uses only the committed derived data and synthetic candidate text; no
protected material is needed or embedded.
"""

import io
import json
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from titan_ki import service  # noqa: E402

FORBIDDEN_KEYS = {"text", "stem", "question_text", "answer", "answers", "correct_answer", "solution", "excerpt", "_excerpt", "sub_parts"}


def walk_keys(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, path
            yield from walk_keys(v, path + "/" + k)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_keys(v, path)


class Envelope(unittest.TestCase):
    def test_every_capability_answers_with_versioned_envelope(self):
        reqs = {"check_source_similarity": {"text": "A completely synthetic sentence about seven blue tables and a lamp."}}
        for cap in service.CAPABILITIES:
            env = service.call(cap, reqs.get(cap, {"subject": "MM"}))
            self.assertEqual(env["service"], "titan-ki")
            self.assertRegex(env["api_version"], r"^1\.\d+\.\d+$")
            self.assertRegex(env["data_version"], r"^tki-[0-9a-f]{16}$")
            self.assertIn(env["data_class"], ("real_derived", "test_fixture"))
            self.assertTrue(env["read_only"])
            self.assertIsInstance(env["missing"], list)

    def test_unknown_capability_and_bad_values_fail_closed(self):
        with self.assertRaises(service.ServiceError):
            service.call("write_question_bank", {})
        with self.assertRaises(service.ServiceError):
            service.call("get_exam_blueprint_priors", {"subject": "Physics"})

    def test_cli_exit_codes(self):
        out = io.StringIO()
        sys.stdin = io.StringIO('{"subject":"MM","exam":"1"}')
        with redirect_stdout(out):
            code = service.main(["get_exam_blueprint_priors"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["status"], "ok")
        sys.stdin = io.StringIO("{not json")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(service.main(["get_marking_patterns"]), 2)
        sys.stdin = sys.__stdin__


class ContentPolicy(unittest.TestCase):
    def test_no_protected_text_fields_in_any_data_file(self):
        data = Path(service.__file__).parent / "data"
        for f in sorted(data.glob("*.json")):
            obj = json.loads(f.read_text(encoding="utf-8"))
            bad = {(k, p) for k, p in walk_keys(obj) if k in FORBIDDEN_KEYS}
            self.assertFalse(bad, f"{f.name} carries forbidden keys {sorted(bad)[:5]}")

    def test_no_local_paths_in_data(self):
        data = Path(service.__file__).parent / "data"
        for f in sorted(data.glob("*.json")):
            raw = f.read_text(encoding="utf-8")
            self.assertNotRegex(raw, r"[A-Za-z]:\\\\|Users/|/home/|AppData", f.name)

    def test_similarity_does_not_echo_text(self):
        secret = "Synthetic probe sentence number forty two about purple kangaroos."
        env = service.call("check_source_similarity", {"text": secret})
        self.assertNotIn("kangaroos", json.dumps(env))


class Integrity(unittest.TestCase):
    def test_tampered_data_is_refused(self):
        import shutil
        import tempfile
        src = Path(service.__file__).parent / "data"
        with tempfile.TemporaryDirectory() as tmp:
            for f in src.glob("*.json"):
                shutil.copy(f, tmp)
            p = Path(tmp) / "marking_patterns.json"
            p.write_text(p.read_text(encoding="utf-8").replace("{", "{ ", 1), encoding="utf-8")
            old = os.environ.get("TITAN_KI_DATA")
            os.environ["TITAN_KI_DATA"] = tmp
            service._cache.clear()
            try:
                with self.assertRaises(service.ServiceError):
                    service.call("get_marking_patterns", {})
            finally:
                if old is None:
                    os.environ.pop("TITAN_KI_DATA")
                else:
                    os.environ["TITAN_KI_DATA"] = old
                service._cache.clear()


class Knowledge(unittest.TestCase):
    def test_methods_curriculum_matches_official_structure(self):
        g = service.call("get_curriculum_graph", {"subject": "MM", "unit": "U34"})["result"]
        content = [n for n in g["nodes"].values() if n["type"] == "content"]
        self.assertEqual(len(content), 44)  # 6 + 6 + 10 + 22 dot points in the 2023-2027 Study Design
        aos = sorted(n["name"] for n in g["nodes"].values() if n["type"] == "area_of_study")
        self.assertEqual(aos, ["Algebra, number and structure", "Calculus", "Data analysis, probability and statistics",
                               "Functions, relations and graphs"])

    def test_vcaa_blueprints_respect_official_totals_and_are_not_pooled(self):
        r = service.call("get_exam_blueprint_priors", {"subject": "MM", "source_stratum": "all", "curriculum_era": "all"})["result"]
        for b in r["blueprints"]:
            self.assertIn(b["source_stratum"], ("vcaa_official", "commercial_trial", "school_or_teacher", "unknown"))
        e2 = [b for b in r["blueprints"] if b["id"] == "bp:MM:E2:vcaa_official:sd2023"][0]
        self.assertEqual(e2["official_constraints"]["total_marks"], 80)
        self.assertEqual(e2["metrics"]["total_marks"]["mean"], 80)
        shares = sum(v["mean"] for v in e2["metrics"]["aos_mark_share"].values())
        self.assertAlmostEqual(shares, 1.0, places=2)

    def test_difficulty_evidence_is_real_and_marks_missing_fields(self):
        env = service.call("get_difficulty_evidence", {"subject": "MM", "exam": "2"})
        items = env["result"]["items"]
        self.assertGreater(len(items), 100)
        self.assertTrue(all(0 <= it["observed_facility"] <= 1 for it in items))
        self.assertTrue(all(it["evidence_source"] == "vcaa_examination_report" for it in items))
        self.assertTrue(all(it["observed_discrimination"] is None for it in items))
        self.assertIn("observed_discrimination", {m["field"] for m in env["missing"]})

    def test_dependency_graphs_are_computable(self):
        r = service.call("get_cognitive_structure", {"subject": "MM", "exam": "2", "question_type": "extended response", "limit": 30})["result"]
        graphs = [i["dependency"] for i in r["items"] if i["dependency"]]
        self.assertTrue(graphs)
        for g in graphs:
            labels = set(g["nodes"])
            for a, b, t in g["edges"]:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                self.assertIn(t, {"context", "sub_context", "segment_context", "explicit_reference", "hence", "provides_result", "uses_definition"})

    def test_structure_suggestions_are_diverse_and_respect_exclusions(self):
        req = {"subject": "MM", "exam": "2", "area_of_study": "VCE.MM.U34.AOS3", "n": 6}
        first = service.call("suggest_question_structures", req)["result"]["suggestions"]
        self.assertEqual(len(first), 6)
        self.assertEqual(len({s["combination_id"] for s in first}), 6)
        used = [s["combination_id"] for s in first]
        again = service.call("suggest_question_structures", dict(req, exclude_combination_ids=used))["result"]["suggestions"]
        self.assertFalse({s["combination_id"] for s in again} & set(used))
        blob = json.dumps(first)
        for k in FORBIDDEN_KEYS:
            self.assertNotIn(f'"{k}"', blob)

    def test_difficulty_match_grades_and_rounding(self):
        r = service.call("get_difficulty_evidence", {"subject": "MM", "limit": 100000})["result"]
        self.assertEqual(r["total_items"], sum(r["match_counts"].values()))
        for it in r["items"]:
            self.assertIn(it["match"], {"exact", "medium", "none"})
            self.assertEqual(it["item_id"] is None, it["match"] == "none")
            if it["facility_method"] == "distribution":
                self.assertIsNotNone(it["facility_from_official_mean"])
                self.assertIsNotNone(it["within_rounding"])
        exact = service.call("get_difficulty_evidence", {"subject": "MM", "match": "exact", "limit": 5})["result"]
        self.assertTrue(all(i["match"] == "exact" and i["marks_agree"] for i in exact["items"]))

    def test_out_of_scope_object_is_flagged(self):
        r = service.call("get_curriculum_constraints", {"subject": "MM", "exam": "1", "math_objects": ["derivative", "complex_numbers"]})["result"]
        self.assertEqual(r["object_scope_check"]["derivative"]["status"], "in_study_design")
        self.assertEqual(r["object_scope_check"]["complex_numbers"]["status"], "not_found_by_rules")
        self.assertEqual(r["examination_specification"]["technology"], "technology-free")


if __name__ == "__main__":
    unittest.main()
