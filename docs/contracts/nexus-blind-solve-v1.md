# Contract Specification: `nexus-blind-solve/v1` (with `athena-student-document-v1` Compatibility)

- **Status**: ACTIVE (`Phase VI SAPIENCE`)
- **Producer / Solver**: NEXUS (`vce-math-intelligence`, `feature/mathematical-intelligence-engine`)
- **Primary Consumer**: ATHENA (`pie`, `vce_pie.prometheus.nexus`)
- **Governance Rule**: Student-visible inputs only; strict fail-closed rejection of any author answer, mark scheme, seed, or retrieval leakage.

## 1. Supported Request Schemas (`BlindSolveRequest`, `extra="forbid"`)

Both versions are validated fail-closed via Pydantic `ConfigDict(extra="forbid")`:

1. **`athena-student-document-v1` (ATHENA minimal payload)**:
   ```json
   {
     "version": "athena-student-document-v1",
     "student_text": "Solve $\\ln(2x - 1) = 3$ for $x$."
   }
   ```
2. **`nexus-blind-solve/v1` (Full typed blind-solve payload)**:
   ```json
   {
     "version": "nexus-blind-solve/v1",
     "problem_id": "athena:sample_q1",
     "subject": "Mathematical Methods",
     "question_type": "short answer",
     "marks": 2,
     "student_text": "Given $P(x) = x^3 + a x + 2$ has $(x-1)$ as a factor, find $a$.",
     "parts": [],
     "options": [],
     "visual_evidence": null,
     "has_figure": false,
     "formula_evidence_clean": true,
     "uncertainty_flags": []
   }
   ```

Any unexpected key (e.g., `author_answer`, `answer_key`, `mark_scheme`, `generation_seed`, `teacher_notes`, `internal_ir`) is immediately rejected (`ValidationError` / HTTP `422`).

## 2. Isolation Protocol (`IsolatedBlindSolveCoordinator`)

1. Instantiates a fresh stateless `SapienceReasoner()` per problem (no shared solver cache, no retrieval client, `retrieval_calls_during_solve = 0`).
2. Computes `input_sha256` over canonical JSON of `BlindSolveRequest` before solving.
3. Solves strictly from student-visible text + explicit `visual_evidence` (abstains fail-closed if `has_figure=True` without verified `visual_evidence`, or if theorems cannot certify domain/answer equivalence).
4. Computes `prediction_sha256` (`compute_prediction_sha256(solve_result)`, excluding wall-clock `latency_ms`) and `frozen_at_utc` *before* any external author-answer comparator runs.

## 3. FastAPI & Python Entrypoints

- **HTTP Route**: `POST /v1/pedagogical/blind-solve` (returns `MathServiceEnvelope` with `payload.blind_solve_record` containing `FrozenBlindSolveRecord`).
- **Python Service**: `PedagogicalMathService.blind_solve_student_document(request)` and `IsolatedBlindSolveCoordinator.solve_one(...)` / `freeze_predictions(...)`.
