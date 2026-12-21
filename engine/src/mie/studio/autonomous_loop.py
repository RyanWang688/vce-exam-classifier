"""Phase XI: True Autonomous Multi-Model Closed-Loop Exam Studio (ZERO pre-written revisions)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel
from mie.frontier.pedagogy_evaluator import InstructionalContextTier
from mie.prometheus.runtime import LocalFoundationClient
from mie.reasoning.ir import SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem
from mie.studio.publisher import MathVisualSpec
from mie.studio.scheduler import (
    AuthorDraftPayload,
    IndependentVerificationResult,
    MultiModelSpecialistScheduler,
    _extract_mc_letter,
    _parse_lenient_json_dict,
)
from mie.studio.standards import ExamBlueprintSpec, ItemSlotSpec

DEFAULT_ATHENA_PIE_SRC = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\pie\src")


class AutonomousItemTrace(StrictModel):
    """Unfiltered Before/After record of one autonomously drafted, verified, and revised item."""

    slot_id: str
    origin: str
    before_math_status: str
    after_math_status: str
    before_ped_verdict: str
    after_ped_verdict: str
    before_score: float
    after_score: float
    before_facility: float
    after_facility: float
    after_difficulty_3class: str
    after_tier: str
    max_dev_cosine_sim: float
    originality_ok: bool
    revision_count: int = 0
    failure_root_cause: str = "none"
    before_defects: list[str] = Field(default_factory=list)
    after_defects: list[str] = Field(default_factory=list)
    initial_author: AuthorDraftPayload
    final_author: AuthorDraftPayload
    final_verification: IndependentVerificationResult


class ExamQualityMetrics(StrictModel):
    """Unfiltered exam-level autonomous studio metrics."""

    track_id: str
    total_items: int
    total_marks: int
    publishable_before: int
    publishable_after: int
    independently_verified_before: int
    independently_verified_after: int
    revised_attempted: int
    revised_recovered: int
    mean_score_before: float
    mean_score_after: float
    easy_count: int
    medium_count: int
    hard_count: int
    diagram_or_table_count: int
    mean_max_dev_cosine: float
    wall_elapsed_s: float


class AutonomousExamResult(StrictModel):
    """Complete result for an autonomously composed, audited, and revised examination."""

    track_id: str
    seed: int
    metrics: ExamQualityMetrics
    items: list[AutonomousItemTrace]


def fetch_athena_pie_seed_pool(
    family_hints: list[str | None],
    *,
    base_seed: int = 100,
    athena_pie_src: Path = DEFAULT_ATHENA_PIE_SRC,
) -> dict[str, dict[str, Any]]:
    """Safely invoke read-only ATHENA `vce_pie` generator (`-B`, `PYTHONDONTWRITEBYTECODE=1`) for requested families."""
    wanted = sorted({h for h in family_hints if h})
    if not wanted or not athena_pie_src.exists():
        return {}
    code = (
        "import json, sys\n"
        "import vce_pie.research as r\n"
        "g = r.research_graph()\n"
        "by_id = {f.id: f for f in r.FAMILIES}\n"
        "wanted = json.loads(sys.argv[1])\n"
        "base_seed = int(sys.argv[2])\n"
        "out = {}\n"
        "for idx, fid in enumerate(wanted):\n"
        "    f = by_id.get(fid)\n"
        "    if f is None:\n"
        "        continue\n"
        "    it = r.construct(r.QuestionSpecification(f.objective, base_seed + idx, family=f.id), g)\n"
        "    v = r.review_student_copy(it, it.student_text)\n"
        "    ans = '; '.join(map(str, v.solution.answers)) if v.solution else ''\n"
        "    crit = list(r.exercise_criteria(v)) if v.solution else []\n"
        "    wr = [str(w.mechanism.id) for w in r.distractors(v.solution)] if v.solution else []\n"
        "    out[fid] = {'family': f.id, 'objective': f.objective, 'student_text': it.student_text, 'answers': ans, 'criteria': crit, 'distractor_mechanisms': wr[:4], 'seed': base_seed + idx}\n"
        "print(json.dumps(out))\n"
    )
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(athena_pie_src)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code, json.dumps(wanted), str(base_seed)],
        capture_output=True,
        text=True,
        env=env,
        timeout=35.0,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    return dict(json.loads(proc.stdout.strip().splitlines()[-1]))


def _build_generation_prompt(
    spec: ExamBlueprintSpec,
    slot: ItemSlotSpec,
    *,
    seed: int,
    athena_seed: dict[str, Any] | None = None,
) -> str:
    """Build strict pedagogical authoring prompt for OmniEdu-Pro-4B (zero pre-written answers)."""
    athena_ctx = ""
    if athena_seed:
        athena_ctx = (
            f"\nATHENA vce_pie Seed Concept (`{athena_seed.get('family')}`, seed={athena_seed.get('seed')}):\n"
            f"Prompt kernel: {athena_seed.get('student_text')}\n"
            f"Exact mathematical output reference: {athena_seed.get('answers')}\n"
            f"Distractor mechanisms: {', '.join(athena_seed.get('distractor_mechanisms') or [])}\n"
            "Adapt/elevate this mathematical kernel into an authentic VCE exam question matching the target slot difficulty, mark allocation, and scaffolding.\n"
        )

    vis_instr = ""
    if slot.visual_kind != "none":
        if slot.visual_kind == "data_table":
            vis_instr = (
                'MUST include `"visual_spec"` with `"kind": "data_table"`, `"title"`, `"table_headers": [...]`, '
                '"table_rows": [[...], ...], and make the question depend directly on values in this table.\n'
            )
        elif slot.visual_kind == "argand_circle":
            vis_instr = 'MUST include `"visual_spec"` with `"kind": "argand_circle"`, `"title"`, `"center_re"`, `"center_im"`, `"radius"` matching the circle $|z - (a+bi)| = r$ in the stem.\n'
        elif slot.visual_kind == "right_triangle":
            vis_instr = 'MUST include `"visual_spec"` with `"kind": "right_triangle"`, `"title"`, `"tri_base_label"`, `"tri_height_label"`, `"tri_hyp_label"`, `"tri_angle_label"` matching your triangle dimensions.\n'
        elif slot.visual_kind == "normal_curve":
            vis_instr = 'MUST include `"visual_spec"` with `"kind": "normal_curve"`, `"title"`, `"norm_mu"`, `"norm_sigma"`, `"shade_a"`, `"shade_b"`.\n'
        else:
            vis_instr = (
                f'MUST include `"visual_spec"` with `"kind": "{slot.visual_kind}"`, `"title"`, `"expr"` (Python math syntax e.g. `"4 - x**2"` or `"sin(pi*x/3)"`), '
                '"x_min", "x_max", "y_min", "y_max", `"shade_a"`, `"shade_b"`, `"x_label"`, `"y_label"` matching the curve in the stem.\n'
            )
    else:
        vis_instr = 'Set `"visual_spec": null`.\n'

    fmt_instr = ""
    if slot.question_type == QuestionType.MULTIPLE_CHOICE:
        fmt_instr = (
            '- MULTIPLE CHOICE (1 mark): Provide `parts: []`, `options: ["A. ...", "B. ...", "C. ...", "D. ...", "E. ..."]` '
            '(4 options for Year 7-10, 5 options A-E for VCE; NO duplicate options, NO "None of the above", every distractor tied to a real misconception).\n'
            '- `expected_final_answers` MUST be `{"main": "<single letter A|B|C|D|E>"}`.\n'
        )
    elif slot.question_type == QuestionType.EXTENDED_RESPONSE:
        fmt_instr = (
            f'- EXTENDED RESPONSE ({slot.marks} total marks): MUST include 2 or 3 progressive scaffolded sub-parts in `parts` ("a", "b", ...) whose integer marks sum to EXACTLY `{slot.marks}` (NEVER emit `parts: []`!).\n'
            '- `expected_final_answers` keys MUST EXACTLY match the `parts` labels (`{"a": "...", "b": "..."}`), each holding ONLY a canonical exact math answer (comma-separated for multiple roots, e.g. `"2, 4"`, NO prose).\n'
        )
    else:
        fmt_instr = (
            f'- SHORT ANSWER ({slot.marks} marks): Clear concise prompt. If multi-part, make `expected_final_answers` match `parts` labels and sum marks to `{slot.marks}`; if single-part (`parts: []`), set `expected_final_answers` to `{{"main": "<exact answer>"}}`.\n'
            '- Put canonical exact LaTeX/numbers ONLY in `expected_final_answers` (comma-separated for multiple roots, e.g. `"2, 4"`, NO prose or "\\text{ and }").\n'
        )

    return (
        f"You are authoring ONE original, classroom-ready mathematics problem (random variation seed={seed}).\n"
        f"Assessment: {spec.title}\n"
        f"Target Grade/Level: {spec.grade_level} | Subject: {spec.subject.value} | Exam Mode: {spec.exam_mode.value if spec.exam_mode else 'Standard'}\n"
        f"Slot ID: {slot.slot_id} | Topic: {slot.topic_area} | AOS: {slot.aos_label}\n"
        f"Target Tier: {slot.target_tier.value} | Target Difficulty: {slot.target_difficulty.upper()} | Marks: {slot.marks}\n"
        f"Scaffolding requirement: {slot.scaffolding_note or 'Clear progressive mathematical steps appropriate for cohort.'}\n"
        f"{athena_ctx}\n"
        "STRICT RULES:\n"
        f"{fmt_instr}"
        f"- {vis_instr}"
        "- Double-check ALL algebra and integrals so there are zero domain contradictions or divergent PDFs (any PDF MUST be normalized on a bounded or finite-integral domain!).\n"
        "- For VCE Exam 1 (Technology-Free), ensure ALL numerical/probability answers are exact fractions, combinations, surds, pi, e, or ln expressions (NEVER decimal approximations!).\n"
        "- In `expected_final_answers`, put ONLY pure canonical mathematical values/expressions (NEVER prose sentences — put explanations inside `worked_solution`).\n"
        "- Escape ALL LaTeX backslashes inside JSON strings as `\\\\` (e.g. `\\\\frac{1}{2}`, `\\\\int_{0}^{1}`) and keep worked solutions concise so JSON closes cleanly.\n"
        "- For HIGH_DISCRIMINATION_CHALLENGE, include multi-step synthesis, parameter bounds, or proof/justification.\n"
        "- For Year 7-10, stay strictly inside age-appropriate Australian curriculum (NO calculus in Year 7-10, NO complex numbers).\n\n"
        "Return ONLY strict valid JSON:\n"
        "{\n"
        '  "stem": "<clear problem stem with LaTeX>",\n'
        '  "parts": [{"label": "a", "text": "...", "marks": 2}],\n'
        '  "options": [],\n'
        '  "expected_final_answers": {"a": "..."},\n'
        '  "answer_format_hints": {"a": "<concise format: exact expression / comma-separated roots / coordinate pair / single letter A-E>"},\n'
        '  "worked_solution": "<complete step-by-step teacher solution>",\n'
        '  "alternative_solution": "<alternative valid method or verification check>",\n'
        '  "marking_guide": ["M1: ...", "A1: ..."],\n'
        '  "common_student_errors": ["misconception 1", "misconception 2"],\n'
        '  "visual_spec": null\n'
        "}"
    )


def _build_revision_prompt(
    spec: ExamBlueprintSpec,
    slot: ItemSlotSpec,
    prior: AuthorDraftPayload,
    defects: list[str],
    suggestions: list[str],
    discrepancies: list[str],
) -> str:
    """Build targeted autonomous revision prompt from NEXUS solver & pedagogy critiques."""
    p = prior.problem
    # Strip any blind solver answer strings so the author must re-derive independently (zero answer leakage)
    sanitized_disc = [
        re.sub(r"independent='[^']*'\s*vs\s*", "independent re-derivation disagreed with ", x)
        for x in discrepancies
    ]
    critique = "\n".join(f"- {x}" for x in (sanitized_disc + defects + suggestions)[:8])
    vis_reminder = ""
    if slot.visual_kind != "none" and (prior.visual_spec is None or prior.visual_spec.kind == "none"):
        if slot.visual_kind == "data_table":
            vis_reminder = '5. MUST include non-null `"visual_spec": {"kind": "data_table", "title": "...", "table_headers": [...], "table_rows": [[...]]}`.\n'
        elif slot.visual_kind == "argand_circle":
            vis_reminder = '5. MUST include non-null `"visual_spec": {"kind": "argand_circle", "title": "...", "center_re": 0.0, "center_im": 0.0, "radius": 2.0}` matching the stem.\n'
        elif slot.visual_kind == "right_triangle":
            vis_reminder = '5. MUST include non-null `"visual_spec": {"kind": "right_triangle", "title": "...", "tri_base_label": "...", "tri_height_label": "...", "tri_hyp_label": "...", "tri_angle_label": "..."}`.\n'
        elif slot.visual_kind == "normal_curve":
            vis_reminder = '5. MUST include non-null `"visual_spec": {"kind": "normal_curve", "title": "...", "norm_mu": 0.0, "norm_sigma": 1.0, "shade_a": -1.0, "shade_b": 1.0}`.\n'
        else:
            vis_reminder = f'5. MUST include non-null `"visual_spec": {{"kind": "{slot.visual_kind}", "title": "...", "expr": "x**2 - 1", "x_min": -3.0, "x_max": 3.0, "y_min": -2.0, "y_max": 6.0}}` matching the curve in the stem.\n'

    return (
        f"Your previous mathematics draft for `{slot.slot_id}` FAILED independent NEXUS audit/verification and MUST be fixed.\n"
        f"Level: {spec.grade_level} | Format: {slot.question_type.value} | Required Total Marks: {slot.marks} | Visual: {slot.visual_kind}\n\n"
        f"=== PREVIOUS DRAFT ===\nStem: {p.stem}\n"
        f"Parts: {[pt.model_dump() for pt in p.parts]}\nOptions: {p.options}\n"
        f"Author Expected Answers: {prior.expected_final_answers}\n"
        f"Worked Solution: {prior.worked_solution}\n\n"
        f"=== NEXUS VERIFICATION & PEDAGOGY CRITIQUE ===\n{critique}\n\n"
        "INSTRUCTIONS TO FIX:\n"
        "1. Repair every mathematical contradiction, sign/arithmetic discrepancy between stem and `expected_final_answers`, or divergent domain.\n"
        f'2. Ensure EVERY sub-part has marks >= 1 and total marks sum to EXACTLY `{slot.marks}` (if `EXTENDED_RESPONSE`, include progressive `parts` `"a"`, `"b"`, ...; if MC, include 4-5 distinct options and `{{"main": "<letter>"}}`).\n'
        "3. `expected_final_answers` keys MUST match `parts` labels (`\"a\"`, `\"b\"`, ... or `\"main\"` if `parts: []`) with PURE canonical math values ONLY (no prose sentences, comma-separated for multi-root, NO decimals in Tech-Free Exam 1) and fill `answer_format_hints` cleanly.\n"
        "4. Fix any missing scaffolding, weak distractors, or missing visual specification, and escape LaTeX backslashes as `\\\\`.\n"
        f"{vis_reminder}"
        "Return ONLY the complete corrected strict JSON object with the exact same schema (`stem`, `parts`, `options`, `expected_final_answers`, `answer_format_hints`, `worked_solution`, `alternative_solution`, `marking_guide`, `common_student_errors`, `visual_spec`)."
    )


def _as_str_list(val: Any) -> list[str]:
    """Normalize string-or-list JSON fields without iterating a plain string char-by-char."""
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str) and val.strip():
        return [seg.strip() for seg in re.split(r"\r?\n|;\s*", val.strip()) if seg.strip()]
    return []


def _parse_author_json(
    raw_content: str,
    spec: ExamBlueprintSpec,
    slot: ItemSlotSpec,
    *,
    origin: str,
) -> AuthorDraftPayload:
    """Parse OmniEdu JSON output cleanly into AuthorDraftPayload without inventing fake solutions."""
    data = _parse_lenient_json_dict(raw_content)
    stem = str(data.get("stem") or f"Draft generation failed to emit valid JSON for {slot.slot_id} ({slot.topic_area}).").strip()

    parts: list[SolverInputPart] = []
    if slot.question_type != QuestionType.MULTIPLE_CHOICE:
        for idx, pt in enumerate(data.get("parts") or []):
            if isinstance(pt, dict) and str(pt.get("text") or "").strip():
                try:
                    pm = max(0, int(pt.get("marks", 1)))
                except Exception:
                    pm = 1
                lbl = str(pt.get("label") or chr(97 + idx)).strip()
                parts.append(SolverInputPart(label=lbl, text=str(pt["text"]).strip(), marks=pm))

    opts = [str(o).strip() for o in (data.get("options") or []) if str(o).strip()] if slot.question_type == QuestionType.MULTIPLE_CHOICE else []
    exp_raw = data.get("expected_final_answers")
    exp_map: dict[str, str] = {}
    if isinstance(exp_raw, dict):
        exp_map = {str(k).strip(): str(v).strip() for k, v in exp_raw.items() if str(v).strip()}
    elif isinstance(exp_raw, str) and exp_raw.strip():
        exp_map = {"main": exp_raw.strip()}

    hints_raw = data.get("answer_format_hints")
    hints_map = (
        {str(k).strip(): str(v).strip() for k, v in hints_raw.items() if str(v).strip()}
        if isinstance(hints_raw, dict)
        else {}
    )

    vis_spec: MathVisualSpec | None = None
    vis_raw = data.get("visual_spec")
    if isinstance(vis_raw, dict) and vis_raw.get("kind") and str(vis_raw.get("kind")) != "none":
        try:
            vis_spec = MathVisualSpec.model_validate(vis_raw)
        except Exception:
            vis_spec = None

    prob = AnonymousStudentProblem(
        problem_id=slot.slot_id,
        subject=spec.subject,
        question_type=slot.question_type,
        marks=slot.marks,
        stem=stem,
        parts=parts,
        options=opts,
        has_figure=(vis_spec is not None and vis_spec.kind not in ("none", "data_table")),
    )
    return AuthorDraftPayload(
        slot_id=slot.slot_id,
        origin=origin,
        grade_level=spec.grade_level,
        subject=spec.subject,
        question_type=slot.question_type,
        marks=slot.marks,
        intended_tier=slot.target_tier,
        exam_mode=spec.exam_mode,
        problem=prob,
        expected_final_answers=exp_map,
        answer_format_hints=hints_map,
        worked_solution=str(data.get("worked_solution") or "").strip(),
        alternative_solution=str(data.get("alternative_solution") or "").strip(),
        marking_guide=_as_str_list(data.get("marking_guide")),
        common_student_errors=_as_str_list(data.get("common_student_errors")),
        visual_spec=vis_spec,
    )


def _extra_blueprint_defects(slot: ItemSlotSpec, draft: AuthorDraftPayload) -> list[str]:
    """Check strict structural blueprint compliance (exact mark sum, visual requirement, MC option count)."""
    errs: list[str] = []
    if draft.problem.parts:
        for pt in draft.problem.parts:
            if pt.marks < 1:
                errs.append(f"Part '({pt.label})' has {pt.marks} marks; every sub-part must carry >= 1 mark.")
        s_marks = sum(pt.marks for pt in draft.problem.parts)
        if s_marks != slot.marks:
            errs.append(f"Part marks sum ({s_marks}) does not equal blueprint requirement ({slot.marks}).")
    elif slot.question_type == QuestionType.EXTENDED_RESPONSE and slot.marks >= 4:
        errs.append(f"Extended response slot ({slot.marks}m) missing structured sub-parts.")
    if slot.question_type == QuestionType.MULTIPLE_CHOICE:
        if len(draft.problem.options) < 4:
            errs.append(f"Multiple-choice slot missing options (found {len(draft.problem.options)}).")
        if len(draft.expected_final_answers) != 1:
            errs.append(f"Multiple-choice item must map a single answer key, found {len(draft.expected_final_answers)}.")
        elif _extract_mc_letter(next(iter(draft.expected_final_answers.values()))) is None:
            errs.append("Multiple-choice expected answer must be a single option letter A-E.")
    if slot.visual_kind != "none" and (draft.visual_spec is None or draft.visual_spec.kind == "none"):
        errs.append(f"Required pedagogical visual (`{slot.visual_kind}`) is missing.")
    if not draft.expected_final_answers:
        errs.append("Missing structured `expected_final_answers` for independent verification.")
    else:
        for k, ans_v in draft.expected_final_answers.items():
            # Strip LaTeX commands before counting natural-language prose words
            no_cmd = re.sub(r"\\[a-zA-Z]+", " ", str(ans_v))
            plain_words = re.findall(r"\b[a-zA-Z]{2,}\b", no_cmd)
            if len(plain_words) >= 5:
                errs.append(f"Prose detected in expected_final_answers['{k}']; emit pure canonical math values and move explanations to worked_solution.")
    return errs


def _classify_failure_root_cause(
    draft: AuthorDraftPayload,
    ver: IndependentVerificationResult,
    ped_verdict: str,
    extra_defs: list[str],
) -> str:
    """Attribute any non-publishable outcome to a clear 4-way root cause."""
    if ped_verdict == "publishable" and ver.status == "independently_verified":
        return "none"
    if (
        ver.status == "cas_defect_rejected"
        or draft.problem.stem.startswith("Draft generation failed")
        or any(
            sig in " ".join(extra_defs)
            for sig in ("Part marks sum", "0 marks", "missing options", "missing structured", "single answer key", "Prose detected")
        )
    ):
        return "author_math_or_structure_error"
    if ver.status == "unverifiable_abstained":
        return "blind_solver_abstention"
    if ver.status == "math_mismatch_rejected":
        notes_joined = " ".join(ver.discrepancy_notes)
        if re.search(r"domain:|Vertex|Maximum|Minimum|Missing blind answer|ambiguous_duplicate", notes_joined, re.I):
            return "verifier_format_mismatch"
        return "author_math_or_structure_error"
    return "pedagogical_or_blueprint_defect"


class AutonomousExamStudio:
    """Orchestrates end-to-end ATHENA/OmniEdu authoring, NEXUS multi-model audit, revision & re-verification."""

    def __init__(
        self,
        scheduler: MultiModelSpecialistScheduler | None = None,
        *,
        max_revisions: int = 2,
    ) -> None:
        self.scheduler = scheduler or MultiModelSpecialistScheduler()
        self.max_revisions = max(0, int(max_revisions))

    @staticmethod
    def _safe_author_chat(
        cli: LocalFoundationClient,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        max_tokens: int = 1500,
    ) -> str:
        """Invoke author model safely with boosted timeout so one slow slot cannot crash an exam batch."""
        if hasattr(cli, "timeout_s"):
            cli.timeout_s = max(float(getattr(cli, "timeout_s", 180.0)), 240.0)
        try:
            res = cli.chat(
                prompt,
                system_prompt=system_prompt,
                enable_thinking=False if cli.spec.supports_thinking else None,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return res.content
        except Exception:
            return ""

    def _draft_batch(
        self,
        cli: LocalFoundationClient,
        spec: ExamBlueprintSpec,
        slots: list[ItemSlotSpec],
        *,
        seed: int,
        athena_seeds: dict[str, dict[str, Any]],
    ) -> list[AuthorDraftPayload]:
        drafts: list[AuthorDraftPayload] = []
        for idx, slot in enumerate(slots):
            a_seed = athena_seeds.get(slot.athena_family_hint or "")
            origin = f"ATHENA-vce_pie({a_seed['family']})+OmniEdu" if a_seed else f"OmniEdu-Author(seed={seed + idx})"
            prompt = _build_generation_prompt(spec, slot, seed=seed + idx, athena_seed=a_seed)
            raw = self._safe_author_chat(
                cli,
                prompt,
                system_prompt="You are a senior Australian VCE & K-12 mathematics examination author. Output ONLY valid strict JSON with double-escaped LaTeX.",
                temperature=0.2,
            )
            parsed = _parse_author_json(raw, spec, slot, origin=origin)
            if parsed.problem.stem.startswith("Draft generation failed") or not parsed.expected_final_answers:
                repair_prompt = (
                    prompt
                    + "\n\nCRITICAL: Your previous output failed strict JSON parsing or omitted `expected_final_answers`. "
                    "Keep `worked_solution` concise (<= 4 lines), escape ALL backslashes as `\\\\`, and close every JSON brace `}`."
                )
                raw_retry = self._safe_author_chat(
                    cli,
                    repair_prompt,
                    system_prompt="Output ONLY ONE complete strict JSON object.",
                    temperature=0.0,
                )
                retried = _parse_author_json(raw_retry, spec, slot, origin=origin)
                if (not retried.problem.stem.startswith("Draft generation failed")) and (retried.expected_final_answers or not parsed.expected_final_answers):
                    parsed = retried
            drafts.append(parsed)
        return drafts

    def _revise_batch(
        self,
        cli: LocalFoundationClient,
        spec: ExamBlueprintSpec,
        slots_and_states: list[tuple[ItemSlotSpec, AuthorDraftPayload, list[str], list[str], list[str]]],
    ) -> list[AuthorDraftPayload]:
        out: list[AuthorDraftPayload] = []
        for idx, (slot, prior, defs, sugs, discs) in enumerate(slots_and_states):
            if prior.problem.stem.startswith("Draft generation failed"):
                fresh_seed = 90000 + sum(ord(c) for c in slot.slot_id) + idx * 17
                prompt = _build_generation_prompt(spec, slot, seed=fresh_seed, athena_seed=None)
                sys_p = "You are a senior Australian VCE & K-12 mathematics examination author. Output ONLY valid strict concise JSON with double-escaped LaTeX."
            else:
                prompt = _build_revision_prompt(spec, slot, prior, defs, sugs, discs)
                sys_p = "You are revising a mathematics exam item to satisfy all verification & pedagogical requirements. Output ONLY strict concise JSON with double-escaped LaTeX."
            raw = self._safe_author_chat(cli, prompt, system_prompt=sys_p, temperature=0.1)
            revised = _parse_author_json(raw, spec, slot, origin=f"{prior.origin}->Revised")
            if revised.problem.stem.startswith("Draft generation failed") or not revised.expected_final_answers:
                raw2 = self._safe_author_chat(
                    cli,
                    prompt + "\nCRITICAL: Keep `worked_solution` concise and emit complete closing `}` JSON.",
                    system_prompt="Output ONLY ONE complete valid JSON object.",
                    temperature=0.0,
                )
                retried = _parse_author_json(raw2, spec, slot, origin=f"{prior.origin}->Revised")
                if not retried.problem.stem.startswith("Draft generation failed"):
                    revised = retried
            out.append(revised)
        return out

    def _audit_stage(
        self,
        spec: ExamBlueprintSpec,
        drafts: list[AuthorDraftPayload],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[IndependentVerificationResult], list[Any]]:
        emb_stats = self.scheduler.batch_embed_and_calibrate(drafts)
        tier_stats = self.scheduler.batch_classify_tier(drafts)
        verifs, ped_reps = self.scheduler.batch_independent_verify_and_audit(drafts)

        # Merge blueprint & anti-inflation guards strictly
        for idx, (d, ts, vr, rep) in enumerate(zip(drafts, tier_stats, verifs, ped_reps, strict=True)):
            slot = spec.slots[idx] if idx < len(spec.slots) and spec.slots[idx].slot_id == d.slot_id else next((s for s in spec.slots if s.slot_id == d.slot_id), spec.slots[0])
            extra = _extra_blueprint_defects(slot, d)
            if ts.get("anti_inflation_note"):
                extra.append(str(ts["anti_inflation_note"]))
            if ts.get("grade_appropriate") is False:
                extra.append(f"Phi-4-mini flagged grade-level mismatch for {spec.grade_level}.")
            if extra or (not emb_stats[idx]["originality_ok"]):
                all_defs = list(rep.pedagogical_defects) + extra
                if not emb_stats[idx]["originality_ok"]:
                    all_defs.append(f"High bank similarity ({emb_stats[idx]['max_dev_cosine_sim']:.3f}); diversify problem context.")
                new_verdict = rep.verdict
                if rep.verdict == "publishable":
                    new_verdict = "rejected_math_defect" if vr.status in ("math_mismatch_rejected", "cas_defect_rejected") else "revision_required"
                ped_reps[idx] = rep.model_copy(
                    update={
                        "predicted_tier": InstructionalContextTier(ts["predicted_tier"]),
                        "pedagogically_acceptable": False,
                        "verdict": new_verdict,
                        "pedagogical_defects": all_defs[:8],
                    }
                )
            else:
                ped_reps[idx] = rep.model_copy(update={"predicted_tier": InstructionalContextTier(ts["predicted_tier"])})
        return emb_stats, tier_stats, verifs, ped_reps

    def build_exam(
        self,
        spec: ExamBlueprintSpec,
        *,
        seed: int = 202612,
        slots_subset: list[ItemSlotSpec] | None = None,
    ) -> AutonomousExamResult:
        """Execute full staged autonomous exam generation, verification, revision & re-audit."""
        t0 = time.perf_counter()
        active_slots = slots_subset or list(spec.slots)
        athena_seeds = fetch_athena_pie_seed_pool([s.athena_family_hint for s in active_slots], base_seed=seed)

        # Stage 1: Initial Autonomous Authoring (`OmniEdu-Pro-4B`)
        with self.scheduler._run_with_model("omni-edu-pro-4b", ctx_size=3072) as author_cli:
            init_drafts = self._draft_batch(author_cli, spec, active_slots, seed=seed, athena_seeds=athena_seeds)

        # Stage 2: Initial Multi-Model NEXUS Audit + Answer-Isolated Verification
        emb0, _t0, ver0, ped0 = self._audit_stage(spec, init_drafts)

        curr_drafts = list(init_drafts)
        curr_emb = list(emb0)
        curr_ver = list(ver0)
        curr_ped = list(ped0)
        rev_counts = [0] * len(active_slots)

        # Stage 3-4: Autonomous Revision Loops for failing items
        for _round in range(self.max_revisions):
            failing_idx = [
                i
                for i in range(len(active_slots))
                if curr_ped[i].verdict != "publishable"
                or curr_ver[i].status != "independently_verified"
                or not curr_emb[i]["originality_ok"]
            ]
            if not failing_idx:
                break
            req_batch = [
                (
                    active_slots[i],
                    curr_drafts[i],
                    curr_ped[i].pedagogical_defects,
                    curr_ped[i].revision_suggestions,
                    curr_ver[i].discrepancy_notes,
                )
                for i in failing_idx
            ]
            with self.scheduler._run_with_model("omni-edu-pro-4b", ctx_size=3072) as author_cli:
                revs = self._revise_batch(author_cli, spec, req_batch)
            for idx_pos, new_d in zip(failing_idx, revs, strict=True):
                curr_drafts[idx_pos] = new_d
                rev_counts[idx_pos] += 1

            # Re-verify ONLY the revised subset through ALL specialist stages!
            sub_emb, _sub_t, sub_ver, sub_ped = self._audit_stage(spec, revs)
            for j, orig_i in enumerate(failing_idx):
                curr_emb[orig_i] = sub_emb[j]
                curr_ver[orig_i] = sub_ver[j]
                curr_ped[orig_i] = sub_ped[j]

        traces: list[AutonomousItemTrace] = []
        easy_c = med_c = hard_c = diag_c = 0
        rev_attempted = rev_recovered = 0

        for i in range(len(active_slots)):
            if rev_counts[i] > 0:
                rev_attempted += 1
                if curr_ped[i].verdict == "publishable" and curr_ver[i].status == "independently_verified":
                    rev_recovered += 1
            d_cls = str(curr_emb[i]["difficulty_3class"])
            if d_cls == "easy":
                easy_c += 1
            elif d_cls == "medium":
                med_c += 1
            else:
                hard_c += 1
            if curr_drafts[i].visual_spec is not None and curr_drafts[i].visual_spec.kind != "none":
                diag_c += 1

            traces.append(
                AutonomousItemTrace(
                    slot_id=active_slots[i].slot_id,
                    origin=curr_drafts[i].origin,
                    before_math_status=ver0[i].status,
                    after_math_status=curr_ver[i].status,
                    before_ped_verdict=ped0[i].verdict,
                    after_ped_verdict=curr_ped[i].verdict,
                    before_score=ped0[i].overall_score,
                    after_score=curr_ped[i].overall_score,
                    before_facility=float(emb0[i]["predicted_facility"]),
                    after_facility=float(curr_emb[i]["predicted_facility"]),
                    after_difficulty_3class=d_cls,
                    after_tier=curr_ped[i].predicted_tier.value,
                    max_dev_cosine_sim=float(curr_emb[i]["max_dev_cosine_sim"]),
                    originality_ok=bool(curr_emb[i]["originality_ok"]),
                    revision_count=rev_counts[i],
                    failure_root_cause=_classify_failure_root_cause(
                        curr_drafts[i],
                        curr_ver[i],
                        curr_ped[i].verdict,
                        _extra_blueprint_defects(active_slots[i], curr_drafts[i]),
                    ),
                    before_defects=list(ped0[i].pedagogical_defects)[:4],
                    after_defects=list(curr_ped[i].pedagogical_defects)[:4],
                    initial_author=init_drafts[i],
                    final_author=curr_drafts[i],
                    final_verification=curr_ver[i],
                )
            )

        n = max(1, len(traces))
        metrics = ExamQualityMetrics(
            track_id=spec.track_id,
            total_items=len(traces),
            total_marks=sum(t.final_author.marks for t in traces),
            publishable_before=sum(1 for p in ped0 if p.verdict == "publishable"),
            publishable_after=sum(1 for t in traces if t.after_ped_verdict == "publishable"),
            independently_verified_before=sum(1 for v in ver0 if v.status == "independently_verified"),
            independently_verified_after=sum(1 for t in traces if t.after_math_status == "independently_verified"),
            revised_attempted=rev_attempted,
            revised_recovered=rev_recovered,
            mean_score_before=round(sum(p.overall_score for p in ped0) / n, 3),
            mean_score_after=round(sum(t.after_score for t in traces) / n, 3),
            easy_count=easy_c,
            medium_count=med_c,
            hard_count=hard_c,
            diagram_or_table_count=diag_c,
            mean_max_dev_cosine=round(sum(t.max_dev_cosine_sim for t in traces) / n, 4),
            wall_elapsed_s=round(time.perf_counter() - t0, 2),
        )
        return AutonomousExamResult(track_id=spec.track_id, seed=seed, metrics=metrics, items=traces)
