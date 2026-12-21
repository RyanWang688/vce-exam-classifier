# ATHENA-NEXUS Contract: `sophia-educational-intelligence/v1`

- **Version**: `sophia-educational-intelligence/v1` (Phase IX: SOPHIA)
- **Producer**: `vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
- **Primary Consumer**: ATHENA (`vce-exam-classifier` on `feature/pedagogical-intelligence-engine`)
- **Compatibility**: Strictly additive alongside `pedagogical-math-service/v1.0` and `nexus-blind-solve/v1`.

## 1. Runtime HTTP Endpoints (Teacher/Admin Auth Required)

All endpoints return standard `MathServiceEnvelope` payloads (`epistemic_status`, `confidence_or_proof_level`, `constraints_preserved`, `assumptions`, `evidence_lineage`, `failure_or_abstention_reason`, `payload`).

1. **`POST /v1/sophia/curriculum-alignment`**
   - Request: `BlindSolveRequest` (`extra="forbid"`, student-visible prompt only)
   - Response `payload["curriculum_alignment"]`: `CurriculumAlignmentReport` (`unit`, `area_of_study`, `topic_name`, `exam_paper_suitability`, `prerequisites`, `cognitive_level`, `knowledge_graph_matches`)

2. **`POST /v1/sophia/estimate-difficulty`**
   - Request: `{ "question": BlindSolveRequest, "position_fraction": float|null, "use_pairwise": bool }`
   - Response `payload["difficulty_assessment"]`: `DifficultyAssessmentReport` separating 5 explicit constructs:
     - `predicted_facility` ($\hat{p} \in [0.05, 0.98]$), `irt_difficulty_logit` ($\hat{b}$), `uncertainty_se`, `calibrated_difficulty_tier` (`1..5`), `difficulty_3class` (`easy|medium|hard`)
     - `structural_complexity_score` (`[0, 1]`)
     - `subjective_teacher_tier` (`1..5`)
     - `cognitive_demand_profile` (8 dimensions: `procedural_vs_conceptual`, `multi_step_chain_depth`, `misconception_trap_density`, `representation_translation_load`, `algebraic_cas_friction`, `prerequisite_breadth`, `visual_reasoning_demand`, `estimated_cohort_pass_pct`)
     - `time_and_curriculum_load` (`expected_minutes`, `marks`, `minutes_per_mark`, `exam_mode_suitability`, `out_of_syllabus_risk`, `time_pressure_index`)
     - `cohort_ability_note`, `explanation`, `calibration_method`

3. **`POST /v1/sophia/diagnose-student`**
   - Request: `{ "question": BlindSolveRequest, "student_work": str, "marking_rubric": str|null }`
   - Response `payload["student_diagnosis"]`: `StudentDiagnosisReport` (`is_answer_correct`, `method_soundness`, `explanation_sufficiency`, `misconception_category`, `estimated_method_marks`, `estimated_answer_marks`, `socratic_hint`, `recommended_remediation`)

4. **`POST /v1/sophia/vet-item`**
   - Request: `{ "question": BlindSolveRequest, "proposed_solution": str|null, "exam_mode": str|null }`
   - Response `payload`: `item_vetting` (`cas_check: CasSolvabilityCheckResult` + `pedagogical_quality: PedagogicalQualityReport` + `final_ambiguity_or_solvability_risk` + `blocking_reasons`).
   - **Invariant**: If `CasSolvabilityPrecheck` proves an improper divergent PDF, empty real domain, or out-of-syllabus topic, `epistemic_status` is set deterministically to `PROVED_INCORRECT` with `constraints_preserved=false` and `ambiguity_or_solvability_risk="blocking"` even if an attached LLM gives a permissive score.

5. **`POST /v1/sophia/evaluate-exam`**
   - Request: `{ "exam_id": str, "exam_mode": str, "questions": list[BlindSolveRequest], "use_llm_for_per_item_aos": bool }`
   - Response `payload["exam_blueprint_evaluation"]`: `ExamBlueprintEvaluationReport` (`total_marks`, `target_marks`, `expected_minutes`, `target_minutes`, `aos_mark_distribution`, `aos_share_pct`, `difficulty_3class_distribution`, `mean_predicted_facility`, `difficulty_gradient_spearman`, `exam_mode_conflicts`, `out_of_syllabus_items`, `blocking_solvability_items`, `warnings`, `overall_quality_verdict`).

## 2. Safety & Separation Guarantees
- Answer/rubric fields (`author_answer`, `mark_scheme`) are forbidden (`extra="forbid"`) on difficulty, curriculum, and blueprint payloads.
- All local model calls are strictly loopback-bound (`127.0.0.1` CUDA `llama-server`) with zero external paid API usage.
- Formal 10-question independent evaluation remains **`0/10 BLOCKED`** pending custodian sign-off under `ATHENA_CONVERGENCE_TEN_PREFLIGHT.md`.
