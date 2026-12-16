"""PROMETHEUS Phase VIII: Educational Foundation Intelligence for VCE Mathematical Methods."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import Field

from mie.data.schemas import StrictModel, Subject
from mie.knowledge_graph.vcaa_graph import VCEKnowledgeGraph, build_default_vcaa_knowledge_graph
from mie.prometheus.runtime import LocalFoundationClient
from mie.prometheus.solver import _extract_json_payload
from mie.sapience.world_model import AnonymousStudentProblem

_JSON_BACKSLASH_RE = re.compile(r'(?<!\\)\\(?![\\"/bfnrtu])')


def _safe_parse_edu_json(text: str) -> dict[str, object]:
    payload = _extract_json_payload(text)
    if payload is not None:
        return payload
    s = (text or "").strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end > start:
        chunk = _JSON_BACKSLASH_RE.sub(r"\\\\", s[start : end + 1])
        try:
            obj = json.loads(chunk)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {}


class CurriculumAlignmentReport(StrictModel):
    """VCAA VCE Mathematical Methods curriculum, prerequisite & difficulty classification."""

    problem_id: str
    unit: str = "Unit 3 & 4"
    area_of_study: str
    topic_name: str
    exam_paper_suitability: Literal["Exam 1 (Tech-Free)", "Exam 2 (CAS)", "Both"] = "Both"
    prerequisites: list[str] = Field(default_factory=list)
    difficulty_tier: int = Field(default=3, ge=1, le=5)
    cognitive_level: Literal["Fluency", "Understanding", "Problem Solving & Modelling"] = "Understanding"
    vcaa_rationale: str = ""
    knowledge_graph_matches: list[str] = Field(default_factory=list)
    model_used: str = ""
    latency_ms: float = 0.0


class StudentDiagnosisReport(StrictModel):
    """VCE Examiner-aligned student work diagnosis (Method vs Answer vs Explanation)."""

    problem_id: str
    is_answer_correct: bool = False
    method_soundness: Literal["sound", "partially_sound", "flawed"] = "partially_sound"
    explanation_sufficiency: Literal["sufficient", "partial", "insufficient"] = "partial"
    misconception_category: str = ""
    misconception_detail: str = ""
    estimated_method_marks: int = Field(default=0, ge=0)
    estimated_answer_marks: int = Field(default=0, ge=0)
    socratic_hint: str = ""
    recommended_remediation: str = ""
    model_used: str = ""
    latency_ms: float = 0.0


class PedagogicalQualityReport(StrictModel):
    """Question review & VCE pedagogical quality gate for ATHENA."""

    problem_id: str
    vcaa_aligned: bool = True
    ambiguity_or_solvability_risk: Literal["none", "minor", "blocking"] = "none"
    estimated_difficulty_tier: int = Field(default=3, ge=1, le=5)
    estimated_marks_appropriate: bool = True
    distractor_analysis: str = ""
    educational_value_score: int = Field(default=4, ge=1, le=5)
    review_notes: list[str] = Field(default_factory=list)
    model_used: str = ""
    latency_ms: float = 0.0


class VceEducationalIntelligence:
    """Combines Open Educational Foundation Model + VCAA Knowledge Graph for K-12/VCE pedagogy."""

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        knowledge_graph: VCEKnowledgeGraph | None = None,
        enable_thinking: bool = False,
    ) -> None:
        self.client = client
        self.kg = knowledge_graph or build_default_vcaa_knowledge_graph()
        self.enable_thinking = enable_thinking

    def _kg_context(self, text: str) -> tuple[list[str], list[str]]:
        matches = self.kg.match_solution_strategies(text, subject=Subject.MATHEMATICAL_METHODS, top_k=3)
        strat_names = [f"{s.node_id}: {s.name}" for s, _ in matches]
        prereqs: list[str] = []
        low = (text or "").lower()
        for cid, c in self.kg.concepts.items():
            if c.subject != Subject.MATHEMATICAL_METHODS:
                continue
            if any(w in low for w in c.title.lower().split() if len(w) > 4):
                for pr in self.kg.get_prerequisites(cid):
                    if pr.title not in prereqs:
                        prereqs.append(pr.title)
        return strat_names, prereqs[:5]

    def _format_problem(self, problem: AnonymousStudentProblem) -> str:
        lines = [
            f"Subject: {problem.subject.value}",
            f"Type: {problem.question_type.value} | Allocated Marks: {problem.marks}",
            f"Stem: {problem.stem.strip()}",
        ]
        if problem.options:
            letters = "ABCDEFGHIJ"
            lines.append("Options: " + " | ".join(f"{letters[i]}={o}" for i, o in enumerate(problem.options)))
        if problem.parts:
            lines.append("Parts: " + " ; ".join(f"({p.label})[{p.marks}m] {p.text}" for p in problem.parts))
        return "\n".join(lines)

    def analyze_curriculum_alignment(
        self,
        problem: AnonymousStudentProblem,
        *,
        image_paths: list[Path] | None = None,
    ) -> CurriculumAlignmentReport:
        """Align a math problem to VCAA Units 1-4 Areas of Study, Tech-Free vs CAS paper, and difficulty 1-5."""
        kg_matches, kg_prereqs = self._kg_context(
            problem.stem + "\n" + "\n".join(p.text for p in problem.parts)
        )
        if self.client is None:
            return CurriculumAlignmentReport(
                problem_id=problem.problem_id,
                area_of_study="Functions, relations and graphs / Calculus",
                topic_name=kg_matches[0] if kg_matches else "VCE Mathematical Methods",
                prerequisites=kg_prereqs,
                knowledge_graph_matches=kg_matches,
                vcaa_rationale="Deterministic KG fallback (no local foundation model attached).",
                model_used="deterministic-kg-only",
            )

        prompt = (
            "Classify the following Victorian VCE Mathematical Methods question against the VCAA Study Design.\n"
            f"{self._format_problem(problem)}\n"
            f"Candidate KG strategies: {kg_matches}\n"
            f"Candidate prerequisites: {kg_prereqs}\n\n"
            "Guidance on Exam 1 vs Exam 2: Exam 1 is 1-hour Technology-Free (exact arithmetic, standard derivatives/integrals, clean sketches, small integer binomial/normal parameters). "
            "Exam 2 is 2-hour CAS-enabled (includes Multiple Choice, decimals/round to d.p., messy equations, continuous/normal numerical CDF, extended multi-part modelling).\n"
            "Output ONLY a valid JSON object:\n"
            "{\n"
            '  "unit": "Unit 1 & 2" or "Unit 3 & 4",\n'
            '  "area_of_study": "AOS 1: Functions, relations and graphs" | "AOS 2: Algebra, number and structure" | "AOS 3: Calculus" | "AOS 4: Data analysis, probability and statistics",\n'
            '  "topic_name": "<specific VCE topic>",\n'
            '  "exam_paper_suitability": "Exam 1 (Tech-Free)" | "Exam 2 (CAS)" | "Both",\n'
            '  "prerequisites": ["...", "..."],\n'
            '  "difficulty_tier": 1..5,\n'
            '  "cognitive_level": "Fluency" | "Understanding" | "Problem Solving & Modelling",\n'
            '  "vcaa_rationale": "<concise 1-2 sentence pedagogical justification>"\n'
            "}"
        )
        res = self.client.chat(
            prompt,
            system_prompt="You are a senior VCAA VCE Mathematical Methods curriculum specialist. Output strict valid JSON.",
            image_paths=image_paths,
            enable_thinking=self.enable_thinking if self.client.spec.supports_thinking else None,
            max_tokens=1024,
        )
        data = _safe_parse_edu_json(res.content)
        exam_suit = str(data.get("exam_paper_suitability") or "Both")
        if exam_suit not in ("Exam 1 (Tech-Free)", "Exam 2 (CAS)", "Both"):
            exam_suit = "Exam 2 (CAS)" if problem.options else "Both"
        cog = str(data.get("cognitive_level") or "Understanding")
        if cog not in ("Fluency", "Understanding", "Problem Solving & Modelling"):
            cog = "Understanding"
        try:
            diff_i = max(1, min(5, int(data.get("difficulty_tier") or 3)))
        except Exception:
            diff_i = 3
        prereqs_raw = data.get("prerequisites")
        prereqs = [str(x) for x in prereqs_raw] if isinstance(prereqs_raw, list) else kg_prereqs
        return CurriculumAlignmentReport(
            problem_id=problem.problem_id,
            unit=str(data.get("unit") or "Unit 3 & 4"),
            area_of_study=str(data.get("area_of_study") or "AOS 3: Calculus"),
            topic_name=str(data.get("topic_name") or (kg_matches[0] if kg_matches else "Mathematical Methods")),
            exam_paper_suitability=exam_suit,  # type: ignore[arg-type]
            prerequisites=prereqs or kg_prereqs,
            difficulty_tier=diff_i,
            cognitive_level=cog,  # type: ignore[arg-type]
            vcaa_rationale=str(data.get("vcaa_rationale") or res.content[:240]),
            knowledge_graph_matches=kg_matches,
            model_used=self.client.spec.model_key,
            latency_ms=res.latency_ms,
        )

    def diagnose_student_work(
        self,
        problem: AnonymousStudentProblem,
        student_work: str,
        *,
        marking_rubric: str | None = None,
    ) -> StudentDiagnosisReport:
        """Identify student misconceptions, separate Method vs Answer vs Explanation marks, and generate Socratic scaffolding."""
        if self.client is None:
            return StudentDiagnosisReport(
                problem_id=problem.problem_id,
                misconception_category="unknown",
                misconception_detail="No local educational foundation model attached.",
                model_used="none",
            )
        rubric_blk = f"\nMarking Context: {marking_rubric}" if marking_rubric else ""
        prompt = (
            "Evaluate the following student mathematical response as an expert VCE Mathematical Methods assessor & coach.\n"
            f"{self._format_problem(problem)}{rubric_blk}\n\n"
            f"Student Response:\n{student_work.strip()}\n\n"
            "Carefully distinguish: (1) conceptual misconception vs algebraic/arithmetic slip vs missing domain/explanation justification, "
            "(2) VCE Method Mark (M) vs Answer Mark (A), and (3) give a Socratic guiding question without simply revealing the final answer blindly.\n"
            "Output ONLY strict JSON:\n"
            "{\n"
            '  "is_answer_correct": true|false,\n'
            '  "method_soundness": "sound" | "partially_sound" | "flawed",\n'
            '  "explanation_sufficiency": "sufficient" | "partial" | "insufficient",\n'
            '  "misconception_category": "<none | chain_rule_omission | log_domain_error | conditional_denom_error | boundary_omission | arithmetic_slip | incomplete_justification | other>",\n'
            '  "misconception_detail": "<concise explanation of what the student did right/wrong>",\n'
            '  "estimated_method_marks": <int >= 0>,\n'
            '  "estimated_answer_marks": <int >= 0>,\n'
            '  "socratic_hint": "<guiding question or hint for student>",\n'
            '  "recommended_remediation": "<concept or skill to review>"\n'
            "}"
        )
        res = self.client.chat(
            prompt,
            system_prompt="You are a senior VCE Mathematical Methods diagnostic tutor. Output strict valid JSON.",
            enable_thinking=self.enable_thinking if self.client.spec.supports_thinking else None,
            max_tokens=1024,
        )
        data = _safe_parse_edu_json(res.content)
        ms = str(data.get("method_soundness") or "partially_sound")
        if ms not in ("sound", "partially_sound", "flawed"):
            ms = "partially_sound"
        es = str(data.get("explanation_sufficiency") or "partial")
        if es not in ("sufficient", "partial", "insufficient"):
            es = "partial"
        return StudentDiagnosisReport(
            problem_id=problem.problem_id,
            is_answer_correct=bool(data.get("is_answer_correct", False)),
            method_soundness=ms,  # type: ignore[arg-type]
            explanation_sufficiency=es,  # type: ignore[arg-type]
            misconception_category=str(data.get("misconception_category") or "other"),
            misconception_detail=str(data.get("misconception_detail") or res.content[:260]),
            estimated_method_marks=max(0, int(data.get("estimated_method_marks") or 0)),
            estimated_answer_marks=max(0, int(data.get("estimated_answer_marks") or 0)),
            socratic_hint=str(data.get("socratic_hint") or ""),
            recommended_remediation=str(data.get("recommended_remediation") or ""),
            model_used=self.client.spec.model_key,
            latency_ms=res.latency_ms,
        )

    def review_pedagogical_quality(
        self,
        problem: AnonymousStudentProblem,
        *,
        proposed_solution: str | None = None,
        image_paths: list[Path] | None = None,
    ) -> PedagogicalQualityReport:
        """Evaluate question authenticity, ambiguity/solvability risks, distractors & educational value for ATHENA."""
        if self.client is None:
            return PedagogicalQualityReport(
                problem_id=problem.problem_id,
                review_notes=["No local educational foundation model attached."],
                model_used="none",
            )
        sol_blk = f"\nProposed Author Solution: {proposed_solution}" if proposed_solution else ""
        prompt = (
            "Review the following mathematics exam item for VCAA VCE Mathematical Methods quality, solvability, and pedagogical merit.\n"
            f"{self._format_problem(problem)}{sol_blk}\n\n"
            "Output ONLY strict JSON:\n"
            "{\n"
            '  "vcaa_aligned": true|false,\n'
            '  "ambiguity_or_solvability_risk": "none" | "minor" | "blocking",\n'
            '  "estimated_difficulty_tier": 1..5,\n'
            '  "estimated_marks_appropriate": true|false,\n'
            '  "distractor_analysis": "<for MC questions evaluate distractor plausibility, else N/A>",\n'
            '  "educational_value_score": 1..5,\n'
            '  "review_notes": ["...", "..."]\n'
            "}"
        )
        res = self.client.chat(
            prompt,
            system_prompt="You are a VCE Mathematical Methods exam vetting panel chair. Output strict valid JSON.",
            image_paths=image_paths,
            enable_thinking=self.enable_thinking if self.client.spec.supports_thinking else None,
            max_tokens=1024,
        )
        data = _safe_parse_edu_json(res.content)
        risk = str(data.get("ambiguity_or_solvability_risk") or "none")
        if risk not in ("none", "minor", "blocking"):
            risk = "minor"
        notes_raw = data.get("review_notes")
        notes = [str(n) for n in notes_raw] if isinstance(notes_raw, list) else [res.content[:220]]
        return PedagogicalQualityReport(
            problem_id=problem.problem_id,
            vcaa_aligned=bool(data.get("vcaa_aligned", True)),
            ambiguity_or_solvability_risk=risk,  # type: ignore[arg-type]
            estimated_difficulty_tier=max(1, min(5, int(data.get("estimated_difficulty_tier") or 3))),
            estimated_marks_appropriate=bool(data.get("estimated_marks_appropriate", True)),
            distractor_analysis=str(data.get("distractor_analysis") or "N/A"),
            educational_value_score=max(1, min(5, int(data.get("educational_value_score") or 4))),
            review_notes=notes,
            model_used=self.client.spec.model_key,
            latency_ms=res.latency_ms,
        )
