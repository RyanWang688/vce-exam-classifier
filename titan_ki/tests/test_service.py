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
                self.assertIn(t, {"context", "sub_context", "segment_context", "task_chain", "explicit_reference", "hence", "provides_result", "uses_definition"})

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


class ExamIntelligenceContract(unittest.TestCase):
    """titan-exam-intelligence/v1: the seven contract capabilities."""

    SCHEMA = json.loads((ROOT / "titan_ki/schemas/titan-exam-intelligence.v1.schema.json").read_text(encoding="utf-8"))

    def calls(self):
        from titan_ki import tei
        paper = {"subject": "MM", "exam": "1", "items": tei.reference_papers("MM", "1")[0]["items"]}
        return {
            "get_curriculum": {"subject": "MM"},
            "get_exam_spec": {"subject": "MM", "exam": "2"},
            "get_exam_blueprint": {"subject": "MM", "exam": "2"},
            "get_difficulty_evidence": {"subject": "MM", "exam": "1", "limit": 3},
            "get_question_design_priors": {"subject": "MM", "exam": "2"},
            "check_blueprint_conformance": {"paper": paper},
            "check_originality_risk": {"candidate": {"question_type": "extended response", "math_objects": ["derivative", "polynomial"],
                                                     "parts": [{"marks": 2, "tasks": ["differentiate"]}, {"marks": 3, "tasks": ["solve"]}],
                                                     "text": "A synthetic prompt about seven blue tables, a lamp and a curious owl."}},
        }

    def test_envelope_superset_and_required_results(self):
        for cap, req in self.calls().items():
            env = service.call(cap, req)
            for k in self.SCHEMA["required"]:
                self.assertIn(k, env, (cap, k))
            self.assertEqual(env["contract_version"], "titan-exam-intelligence/v1")
            self.assertFalse(env["data_quality"]["human_confirmed"])
            for k in self.SCHEMA["$defs"][cap]["result_required"]:
                self.assertIn(k, env["result"], (cap, k))

    def test_official_and_historical_are_separate(self):
        r = service.call("get_exam_blueprint", {"exam": "2"})["result"]
        ids = {x["id"]: x["value"] for x in r["official_requirements"]}
        self.assertEqual(ids["total_marks"], 80)
        self.assertEqual(ids["section_A"]["questions"], 20)
        self.assertEqual(r["historical_preferences"]["status"], "historical_statistics_not_requirements")
        self.assertGreaterEqual(len(r["per_paper"]), 5)
        spec = service.call("get_exam_spec", {"exam": "1"})["result"]["exams"]["1"]
        self.assertEqual((spec["writing_minutes"], spec["total_marks"]), (60, 40))

    def test_conformance_flags_official_violations_and_calibrates(self):
        from titan_ki import tei
        items = [dict(i) for i in tei.reference_papers("MM", "2")[0]["items"]]
        ok = service.call("check_blueprint_conformance", {"paper": {"subject": "MM", "exam": "2", "items": items}})["result"]
        self.assertEqual(ok["summary"]["official_violations"], 0)
        self.assertEqual(len(ok["calibration_real_papers_leave_one_out"]), len(tei.reference_papers("MM", "2")))
        bad = [i for i in items if i["question_type"] != "multiple choice"]
        r = service.call("check_blueprint_conformance", {"paper": {"subject": "MM", "exam": "2", "items": bad}})["result"]
        self.assertEqual(r["summary"]["verdict"], "official_violation")

    def test_originality_finds_copies_and_never_echoes_text(self):
        from titan_ki import tei
        q = next(i for i in tei.reference_papers("MM", "2")[0]["items"] if i["question_type"] != "multiple choice")
        cand = {"question_type": q["question_type"], "math_objects": q["math_objects"],
                "parts": [p for p in q["parts"] if p["marks"] is not None]}
        env = service.call("check_originality_risk", {"candidate": dict(cand, text="seven blue tables and a lamp in a quiet room today")})
        self.assertEqual(env["result"]["structure_evidence"]["matches"][0]["item_id"], q["id"])
        self.assertNotIn("seven blue", json.dumps(env))
        for k, _ in walk_keys(env["result"]):
            self.assertNotIn(k, FORBIDDEN_KEYS - {"text"})

    def test_dependency_is_marked_lower_bound(self):
        d = service.call("get_question_design_priors", {"exam": "2"})["result"]["dependency_structure"]
        self.assertEqual(d["rate_is"], "lower_bound")
        self.assertEqual(d["confidence"], "low")

    def test_call_log_is_opt_in_and_text_free(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "calls.jsonl")
            os.environ["TITAN_KI_CALL_LOG"] = path
            try:
                service.call("check_originality_risk", {"candidate": {"math_objects": ["derivative"], "text": "seven blue tables and lamps"}})
            finally:
                del os.environ["TITAN_KI_CALL_LOG"]
            with open(path, encoding="utf-8") as f:
                rec = f.read()
            self.assertIn("check_originality_risk", rec)
            self.assertNotIn("blue tables", rec)


class ScriptMode(unittest.TestCase):
    def test_cli_as_subprocess_serves_contract_capabilities(self):
        import subprocess
        for cap, req in (("get_exam_spec", {"exam": "1"}), ("get_curriculum_graph", {"subject": "MM"}),
                         ("check_originality_risk", {"candidate": {"math_objects": ["derivative"]}})):
            r = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "titan_ki/service.py"), cap],
                               input=json.dumps(req).encode(), capture_output=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors="replace")[-400:])
            self.assertEqual(json.loads(r.stdout)["status"], "ok")
        r = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "titan_ki/service.py"), "get_exam_blueprint"],
                           input=b'{"subject": "Physics"}', capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(r.stdout)["error"]["code"], "bad_request")


class ConformanceInputs(unittest.TestCase):
    def test_unsupplied_labels_are_not_assessed_rather_than_flagged(self):
        from titan_ki import tei
        items = [{k: v for k, v in i.items() if k not in ("tasks", "cognitive", "math_objects")}
                 for i in tei.reference_papers("MM", "2")[0]["items"]]
        for i in items:
            i["parts"] = [{k: v for k, v in p.items() if k != "tasks"} for p in i["parts"]]
        r = service.call("check_blueprint_conformance", {"paper": {"subject": "MM", "exam": "2", "items": items}})["result"]
        self.assertIn("distinct_tasks", r["summary"]["not_assessed"])
        self.assertIn("cognitive_mark_share", r["summary"]["not_assessed"])
        self.assertFalse([f for f in r["findings"] if "task" in f["metric"] or "cognitive" in f["metric"]])


class DependencyReference(unittest.TestCase):
    def test_blueprint_serves_adjudicated_dependency_reference(self):
        for ex in ("1", "2"):
            r = service.call("get_exam_blueprint", {"subject": "MM", "exam": ex})
            d = r["result"]["dependency_structure_reference"]
            self.assertEqual(len(d["per_paper"]), 6)
            self.assertIn("PENDING_HUMAN_REVIEW", d["adjudicator"])
            lo, hi = d["real_paper_range"]["share_of_leaves_with_prerequisite"]
            self.assertLessEqual(lo, d["pooled"]["share_of_leaves_with_prerequisite"])
            self.assertGreaterEqual(hi, d["pooled"]["share_of_leaves_with_prerequisite"])
            self.assertIn("dependency_reference", r["data_quality"]["labels"] if "labels" in r["data_quality"] else r["data_quality"])
        p = service.call("get_question_design_priors", {"subject": "MM", "exam": "2"})["result"]
        self.assertEqual(p["dependency_structure"]["adjudicated_reference"]["2"]["share_with_dependency"], 1.0)

    def test_dependency_density_needs_declared_complete_labels(self):
        from titan_ki import tei
        items = tei.reference_papers("MM", "2")[0]["items"]
        r = service.call("check_blueprint_conformance", {"paper": {"subject": "MM", "exam": "2", "items": items}})["result"]
        self.assertIn("dependency_density", r["summary"]["not_assessed"])
        flat = [dict(i, dependency_edges=[]) for i in items]
        r = service.call("check_blueprint_conformance", {"paper": {"subject": "MM", "exam": "2", "items": flat,
                                                                   "dependency_labels": "complete"}})["result"]
        self.assertEqual(r["metrics"]["dependency_adjudicated_style"]["share_of_leaves_with_prerequisite"], 0.0)
        self.assertTrue([f for f in r["findings"] if f["kind"] == "outside_adjudicated_range"])
