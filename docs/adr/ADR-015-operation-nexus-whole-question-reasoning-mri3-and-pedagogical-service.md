# ADR-015: Operation NEXUS Whole-Question Reasoning, Standardized Retrieval Protocol, MRI 3.0 Non-Promotion, and Pedagogical Service Contract

## Status
Accepted on `feature/mathematical-intelligence-engine` (Operation NEXUS — Phase V-B, building on Phase V-A `44367ad`). Production acceptance gate remains **HOLD**.

## Context
Operation NEXUS Phase V-B transitions the VCE Mathematical Intelligence Engine from isolated formula parsing (`CanonicalMathIR v2.2`) to end-to-end whole-question mathematical intelligence across five coupled problems:

1. **Retrieval Metric Definition Ambiguity (`P0`)**:
   - Historical reports showed two superficially conflicting pairs of numbers: `59.99%` (Phase IV-D) vs `82.48%` (Phase V-A) for candidate-pool recall, and `60.71%` vs `80.09%` for theoretical retrieval ceilings. Without a single frozen metric contract, candidate-pool recall and final reranking progress cannot be reliably compared across versions or query sets.
2. **Upstream TITAN Data Rotation & Fail-Closed Lifecycle (`P1` & `P6`)**:
   - Downstream formula recovery across R45, `base65.v12`, `base66.v12`, and TITAN `base72` (plus newer `base100`–`base106` upstream exports) requires separating upstream OCR/extraction gains from downstream parser gains via a controlled 4-arm ablation (`A`/`B`/`C`/`D`) and distinguishing parsed formula counts from strictly verified formulas, safely admitted questions, independently solvable questions, and generation-eligible questions.
3. **End-to-End Answer-Isolated Question Solving (`P2`)**:
   - Isolated symbolic equivalence verification cannot solve multi-part VCE exam questions end to end. A dedicated answer-free `QuestionReasoningIR` and `WholeQuestionSolverOrchestrator` are needed with strict schema isolation (`extra="forbid"`), sub-part parameter propagation (`derived_bindings`), operator domain preservation, and conservative abstention when diagrams, qualitative arguments, or incomplete OCR prevent rigorous closure.
4. **Conceptual & Reasoning-Graph Retrieval Generalization (`P3`)**:
   - Even with high candidate pool recall (`96.59%` on frozen `64` queries at `M=120`), Stage-2 reranking must distinguish surface-similar questions with different solve goals (`tangent_normal` vs `area_integral`, `forward_prob` vs `quantile_inverse_prob`, `construct_ci` vs `solve_sample_n`). Furthermore, any new ranking tier (MRI 3.0) must prove zero regression on frozen benchmarks before becoming default.
5. **External Pedagogical Engine Integration & Scientific Readiness (`P4` & `P5`)**:
   - A downstream Pedagogical Intelligence Engine requires a frozen, stateless, fail-closed mathematical service contract (`pedagogical-math-service/v1.0`) so generated items and solutions cannot bypass symbolic validation. Concurrently, `QuantitySpec` requires compound SI rate unit parsing, dimensionless cancellation, and strict scalar-vs-vector sort separation.

## Decision

1. **Frozen Retrieval Metric Protocol `nexus-metrics-v1.0` (`mie.evaluation.retrieval_metrics`)**:
   - Freeze exact definitions and non-empty denominators across all retrieval benchmarks:
     - `standard_recall_at_k`: mean `|top_k intersect rel| / |rel|` (unbounded denominator; corpus ceiling on frozen `64` is `0.6071`).
     - `capped_recall_at_k`: mean `|top_k intersect rel| / min(k, |rel|)`.
     - `candidate_pool_standard_recall`: mean `|pool intersect rel| / |rel|` (`0.9659` at `M=120` on frozen `64`; `0.8248` reported in Phase V-A at prior pool settings).
     - `oracle_topk_recall_within_pool`: mean `min(k, |pool intersect rel|) / |rel|` (`0.5969` on frozen `64` at `M=120`; `0.5999` in IV-D).
     - `fraction_of_theoretical_ceiling`: `standard_recall_at_k / theoretical_standard_recall_ceiling` (`0.4862 / 0.6071 = 0.8009`).
   - Re-label the `128`-query Dev suite (`dev_tuning_evaluation_set_128`) as development-tuned, and require a disjoint `unseen_dev_120` suite tagged `BLOCKED_EXTERNAL_TEACHER_ANNOTATION` until external VCE teachers label relevance.

2. **TITAN Adapter, Occurrence Diffing & 5-Stage Production Admission Funnel (`mie.data.titan_sync`, `mie.data.funnel`)**:
   - Support Contract v1.2 native event replay (`events-65-66.jsonl`) and compatibility adaptation (`adapt_titan_bank_dir_to_v12_records`) without fabricating missing spatial geometry or OMML payloads.
   - Report all five funnel counts distinctly: (1) `safely_parsed_formulas_count`, (2) `strictly_verifiable_formulas_count`, (3) `safely_admitted_questions_count`, (4) `independently_solvable_questions_count`, and (5) `generation_eligible_questions_count` (`0` across R45/`base66`/`base72` until source fidelity + teacher verification clear).

3. **Answer-Isolated Whole-Question Reasoning Core (`mie.reasoning.ir`, `extractor`, `solver`)**:
   - Enforce `SolverInputQuestion` (`ConfigDict(extra="forbid")`) so exam answers, assessor reports, and marking guides cannot enter solver inputs.
   - Lower extracted givens, domain signatures, probability models, implicit equations/systems, and typed `SolveGoal`s into `QuestionReasoningIR`, propagating derived symbolic constants (`k`, `a`, `b`, etc.) sequentially across dependent sub-parts (`part_dependencies`) while verifying inverses, stationary extrema, domain intersections, binomial/normal models, confidence intervals, bounded pure-AST pseudocode traces, and Newton steps.
   - Abstain conservatively whenever visual context (`has_visual=True`), open-ended proofs, OCR corruption (`_OCR_CORRUPTION`), uninterpreted symbols (`_has_uninterpreted`), or incomplete parameter sets prevent closed-form verification.

4. **MRI 3.0 Conceptual & Reasoning Retrieval (`mie.retrieval.reasoning_features`, `reranker`, `engine`) — Non-Promotion Gate**:
   - Implement Given-Operation-Goal triples (`gog:*`), ordered reasoning paths (`rpath:*`), algebraic deformation tags (`deform:*`), domain signatures (`domsig:*`), per-subpart reasoning isolation, and goal-axis / domain-boundary conflict penalties.
   - **Evidence-driven gating decision**: Because MRI 3.0 (`6_MRI3_Full_M120`) improved `unseen_dev_120` (`0.0780` vs `0.0731` StdR@10; `0.3519` vs `0.3359` nDCG@10) and `dev_tuning_evaluation_set_128` vs raw baselines, yet showed a slight regression vs MRI 2.0 on `frozen_64` nDCG@10 (`0.7729` vs `0.7810`, `frozen64_non_regression = false`), keep `RetrievalQuery.enable_mri3_reasoning: bool = False` by default in production code (`engine.py:181`), retaining MRI 3.0 strictly opt-in for ablation until frozen-64 non-regression is resolved.

5. **Stateless Pedagogical Service Contract `pedagogical-math-service/v1.0` (`mie.service.pedagogical`)**:
   - Freeze 8 capabilities on `PedagogicalMathService`: `formula_parse`, `verify_equivalence`, `solve_question`, `verify_solution`, `verify_constraints`, `retrieve_by_math_intent`, `validate_generated_question`, and `validate_answer_and_reasoning`.
   - Every response returns `MathServiceEnvelope` containing `epistemic_status`, `confidence_or_proof_level`, `constraints_preserved`, `assumptions`, `evidence_lineage`, `failure_or_abstention_reason`, `contract_version`, and `payload`. Sealed splits (`VAL`, `HOLDOUT_SEALED`, `BLIND_*`) raise `DatasetLeakageError` if requested through `retrieve_by_math_intent`.

6. **Scientific Dimension & Vector Sort Safety (`mie.math_semantic.scientific`)**:
   - Enforce additive/equational dimensional consistency (`parse_compound_unit_expression`, `verify_dimensional_consistency`), dimensionless cancellation (`m/m -> {}`), and explicit rejection of vector-to-scalar comparisons (`vec_v = 5 -> consistent=False`) without building a full physics syllabus ahead of schedule.

## Consequences
- **Positive**:
  - End-to-end whole-question solving rises on real `dev` questions from `2/95 (2.11%)` to `16/95 (16.84%)` human-solvable recall (`59.26%` attempted precision) on `dev_diagnostic_tuning_126`, and achieves `7/80 (8.75%)` recall (`70.00%` attempted precision, `96.00%` natural-abstain catch rate) on disjoint `unseen_dev_eval_105`, with `0.0%` constraint loss and `100.0%` self-verification consistency across both sets.
  - All regression gates remain green (`2,100/2,100` math suite, `14/14` sandbox security blocks, `112/112` Phase V-A proof challenge with `0` false proofs, `10/10` predicate retention, `95.08%` pytest statement coverage, `0` Ruff errors, `0` external paid API calls).
- **Trade-offs & Open Risks**:
  - Remaining solver gaps on disjoint `unseen_dev_eval_105` (`8.75%` solvable recall; `3/80` wrong answers on solvable items) confirm that multi-sentence English problem framing, implicit domain cues, and OCR/upstream extraction noise remain the dominant end-to-end bottleneck.
  - Production acceptance (`HOLD`) cannot be lifted until (1) upstream TITAN v1.2 native exports restore missing legacy `base65`/`base66`/`base72` archive continuity, (2) external VCE teacher labels unblock `unseen_dev_120`, and (3) `frozen64_non_regression` passes for MRI 3.0.
