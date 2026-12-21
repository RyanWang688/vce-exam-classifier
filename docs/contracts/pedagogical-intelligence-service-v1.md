# Pedagogical Mathematical Intelligence Service Contract (`pedagogical-math-service/v1.0`)

**Status:** Frozen Contract (Operation NEXUS P4)  
**Producer:** VCE Mathematical Intelligence Engine (`mie.service.pedagogical.PedagogicalMathService`, FastAPI `/v1/pedagogical/*`)  
**Consumer:** 3rd Pedagogical Intelligence Engine (Student Diagnostics, Adaptive Practice, Teacher-Facing Generation)

---

## 1. Mandatory Response Governance Envelope (`MathServiceEnvelope`)

Every response from all 8 frozen endpoints MUST contain:

| Field | Type | Description |
|---|---|---|
| `epistemic_status` | `VerificationEpistemicStatus` | One of `proved_correct`, `proved_equivalent`, `proved_conditional`, `proved_incorrect`, `unverifiable` |
| `confidence_or_proof_level` | `str` | One of `symbolic_exact_proof`, `constraint_verified_derivation`, `heuristic_ranked`, `abstained_fail_closed`, `refused_unverifiable` |
| `constraints_preserved` | `bool` | `True` iff explicit/implicit domains, singularities, units, and branch conditions were preserved end-to-end |
| `assumptions` | `list[str]` | Domain assumptions, physical unit context, and split boundaries applied |
| `evidence_lineage` | `list[str]` | Provenance IDs, `ir_hash:*`, canonical expressions, and solver trace references |
| `failure_or_abstention_reason` | `str \| None` | Explicit diagnostic code or reason when abstained/rejected; `None` only on verified success |
| `contract_version` | `str` | Fixed `"pedagogical-math-service/v1.0"` |
| `payload` | `dict[str, Any]` | Endpoint-specific typed structured payload |

---

## 2. Frozen Endpoints (`/v1/pedagogical/*`)

All REST endpoints enforce `Bearer` Teacher/Admin authentication and Split v4 sealed-split isolation (`403` on any `holdout` / `blind_*` access).

| # | Service Method | HTTP Route | Purpose & Verification Guarantee |
|---|---|---|---|
| 1 | `formula_parse` | `POST /v1/pedagogical/formula-parse` | Parse LaTeX to CanonicalMathIR v2.2+ and audit dimensional homogeneity |
| 2 | `verify_equivalence` | `POST /v1/pedagogical/verify-equivalence` | Symbolic & SI-dimensional equivalence proof with constraint-drop check |
| 3 | `solve_question` | `POST /v1/pedagogical/solve-question` | Answer-free `SolverInputQuestion` (`extra="forbid"`) whole-question solve + step trace |
| 4 | `verify_solution` | `POST /v1/pedagogical/verify-solution` | Independent solve (zero answer leakage) + symbolic/MC comparison against `candidate_answer` |
| 5 | `verify_constraints` | `POST /v1/pedagogical/verify-constraints` | Detect dropped denominator/logarithmic/domain constraints across algebraic transformations |
| 6 | `retrieve_by_math_intent` | `POST /v1/pedagogical/retrieve-by-math-intent` | Concept, reasoning-path (`gog:*`/`rpath:*`), and formula retrieval strictly over non-sealed splits |
| 7 | `validate_generated_question` | `POST /v1/pedagogical/validate-generated-question` | **Non-bypassable publication gate** — approves (`publication_approved=True`) ONLY if formula parse, dimensional consistency, independent solver self-verification, constraint preservation, and `proposed_answer` equivalence all pass |
| 8 | `validate_answer_and_reasoning` | `POST /v1/pedagogical/validate-answer-and-reasoning` | Audits ordered student/pedagogical reasoning chain + final answer, pinpointing `first_invalid_step_index` |

---

## 3. Non-Bypassable Publication Gate Rules (`validate_generated_question`)

A generated question is **never** eligible for student or teacher release unless `payload.publication_approved == True` AND `epistemic_status == "proved_correct"` AND `constraints_preserved == True`:

1. Unresolved placeholders (`{{...}}`, `[INSERT]`, `TBD`), empty stem/answer, or subject mismatch -> immediate refusal.
2. Any formula failing CanonicalMathIR parsing or failing `verify_dimensional_consistency` -> immediate refusal (`proved_incorrect` or `unverifiable`).
3. `WholeQuestionSolverOrchestrator.solve(question)` runs on `SolverInputQuestion` (physically stripped of `proposed_answer`). Any abstention (`unsupported_diagram_dependency`, `partial_solved`, missing closed-form branch) or `constraint_fidelity_verified == False` -> immediate refusal.
4. `proposed_answer` must prove equivalent (`verify_solution`) to the independent solver output.
