# NEXUS → Claude: Final Consolidation Handoff

- **Repository**: `RyanWang688/vce-exam-classifier` (`D:\workshop\vce-math-intelligence`)
- **Branch**: `feature/convergence-final-integration`
- **Code baseline commit**: `b10ce192a441e6aa6f1b2d19adb42351bbc8e6d4`
- **Production Status**: **`HOLD`**
- **Role Transition**: From this handoff onward, **Claude** is the sole system integration and architecture maintenance lead across all three engines. **NEXUS** stops independent architecture expansion and will only execute explicitly assigned mathematical research tasks.

---

## 1. Authoritative Entry Points (`ARCHIMEDES` + `nexus-math-service/v1`)

Use **only** these formal entry points. Historical modules (`sapience`, `noesis`, `prometheus`) remain in the repo strictly for regression/audit history and are **not** production entry points.

| Logical Interface | Python Entry Point | Purpose |
|---|---|---|
| `check_feasibility` | `mie.service.math_service_v1.check_feasibility` | Z3 SMT precondition checks (never substitutes for answer proofs). |
| `verify_structured_task` | `mie.service.math_service_v1.verify_structured_task` | Executes structured `MathTaskSpec` against SymPy + Z3 and registers verified versions immutably. |
| `solve_student_problem` | `mie.service.math_service_v1.solve_student_problem` | Blind student-facing solver consuming `SeparatedStudentProblem` (`student-problem-input/v2`). |
| `verify_visual_evidence` | `mie.service.math_service_v1.verify_visual_evidence` | Verifies `to_scale` curve trace coordinates & y-intercept; refuses `not_to_scale` as exact proof. |
| `verify_exam_bundle` | `mie.service.math_service_v1.verify_exam_bundle` | Per-part exam verification rollup with honest `verified / unverified / failed` mark accounting. |
| `estimate_difficulty` | `mie.service.math_service_v1.estimate_difficulty` | Content-only difficulty prior + uncertainty; returns `None` (`low_confidence_content_only`) for MCQ. |
| `grade_trusted_submission` | `mie.service.math_service_v1.grade_trusted_submission` | Tamper-proof grading reading reference answer & marks strictly from server-side registry. |
| `evaluate_student_answer` | `mie.service.math_service_v1.evaluate_student_answer` | Answer equivalence via `Math-Verify` + optional `Maxima` CLI cross-check. |

Core kernel modules under `engine/src/mie/archimedes/`:
- `kernel.py`: `CanonicalDomain`, `ObligationBundle`, `ObligationProof`, `canonical_content_hash`, `validate_math_object`, `solve_and_verify`, `verify_proof_token`.
- `student_contract.py`: `SeparatedStudentProblem`, `StudentPartInput`, `VisualEvidenceInput`, `export_student_input_schema` (`student-problem-input/v2`).
- `student_bridge.py`: `parse_domain_qualifier`, `combine_domains`, `hash_visual_evidence`, `solve_separated_student_problem`, `solve_anonymous_student_problem`.
- `graph_verifier.py`: `GraphVerificationResult`, `verify_graph_spec`.
- `registry.py`: `PersistentVerifiedRegistry`.

---

## 2. Unified Contracts & JSON Schemas

- `docs/contracts/nexus-math-service-v1.schema.json` — cross-engine service contract (`nexus-math-service/v1`).
- `docs/contracts/student-problem-input-v2.schema.json` — updated with `scale_status` (`to_scale | not_to_scale | unknown`), `labels`, `asymptotes`, `claimed_y_intercept` on `VisualEvidenceInput`.
- `engine/src/mie/service/contract_v1.py` — Pydantic models for all service requests/responses.
- `engine/src/mie/convergence/ir.py` — `QuestionIR`, `PartIR`, `ConstraintSpec`, `compute_obligation_id`.

Proof binding invariant:
- Every `ObligationProof` binds `exam_id`, `question_id`, `part_id`, `content_version`, `context` (including `exam_instructions`), `prompt_text`, `math_object_kind`, `expr`, `var`, `domain`, `conditions`, `goal`, `params`, `options`, `key`, `graph_hash`, `claimed_answer`, `rubric`, `marks`, and `uses` via SHA-256 (`arch_<24hex>`). Any edit invalidates the hash and `proof_token`.

---

## 3. Open-Source Math Backends — Verified Runtime Status

| Component | Version | License | Status | Notes |
|---|---|---|---|---|
| **SymPy** | `1.14.0` | BSD-3 | **Live & Integrated** | `solveset`, `diff`, `integrate`, `function_range`, `calculus.util.minimum` (symbolic PDF non-negativity). |
| **Z3 (`z3-solver`)** | `5.5.0.0` | MIT | **Live & Integrated** | Integer sample-count feasibility, constraint checks, strict `obligation_id` binding. |
| **Math-Verify** | `0.9.0` | Apache-2.0 | **Live & Integrated** | Student LaTeX answer equivalence inside `evaluate_student_answer`. |
| **Numbas exporter** | Node.js verified | Apache-2.0 | **Partial / Exporter Only** | `.exam` exporter + Node.js validation exists (`numbas_exporter.py`); `D:\apps\WebStorm 2022.1\node.EXE` present. |
| **Maxima** | `5.49.0` (target) | GPLv2 | **NOT INSTALLED** | `find_maxima_binary()` returns `None`. Winget installer is NSIS (requires admin/UAC; previously canceled with `0x800704c7`). Adapter `mie.convergence.maxima_backend` honestly reports `unavailable`. |
| **STACK / goemaxima** | — | GPLv3 | **NOT INSTALLED** | Depends on Maxima backend; not yet deployed locally. |
| **Local Math LLM** | — | — | **NOT INSTALLED** | `D:\workshop\vce-omni\weights` holds OCR/layout models only (PaddleOCR-VL-1.8, MinerU, Docling, Pix2Text, UniMERNet). No Ollama / GGUF math LLM present. |

To enable Maxima manually (single elevated PowerShell command, zero UAC bypass):
```powershell
winget install --id MaximaTeam.Maxima --exact
```

---

## 4. Independent Student-Facing Solver (`student-problem-input/v2`)

Implemented in `mie.archimedes.student_bridge`:
- **Consumes all 8 fields**: `exam_instructions`, `question_context`, `student_stem`, `mathematical_expressions`, `question_parts`, `options`, `visual_evidence`, `marks`.
- **Domain propagation across ALL goals**: `active_domain` is parsed and intersected (`sp.Intersection`) across `exam_instructions`, `question_context`, and `student_stem`, then passed to `composition_eval`, `solve_equation`, `area_integral`, `tangent_gradient`, and `function_analysis_multipart` (plus `kernel.py` bounds guards on `definite_integral` and `average_value`).
- **Fail-closed guarantees**:
  - Unparseable explicit domain qualifier → `status="abstained"`, `category="domain_unparsed"`.
  - Empty domain intersection → `status="failed"`, `category="domain_conflict"`.
  - Out-of-domain evaluation/tangent/integral → `status="failed"`, `OUT_OF_DOMAIN`.
  - `For x in [0,1], the gradient of f(x) = x² at x = 2 is` → `failed` (never `solved: 4`).
  - `For x in [0,1], the solution of 2x = 6 is` → `failed`, `∅` (never `solved: 3`).
  - `sum(part.marks) != problem.marks` → `failed`, `contradictory_marks`.
  - Duplicate mathematically equivalent MCQ options (correct or distractor) → `failed`.
  - Visual contradiction on `to_scale` trace points → `failed`, `visual_contradiction`.
  - `not_to_scale` diagrams → never used as exact numerical proof.
- **Honest scope limitation**: Currently uses deterministic symbolic/regex reconstruction over a bounded set of student phrasing families. General open-ended VCE Extended Response natural-language questions return `status="abstained"` (`unparsed_general_math`). **Do not represent this as general LLM-based student-paper solving.**

---

## 5. Structured Evidence for Future Student Error Diagnosis & Learning Profiles

Without building any competing profile/UI/teaching platform, NEXUS responses already emit structured, auditable evidence Claude can store in its future API-driven learner profile:
- `IndependentStudentSolution`: `problem_id`, `status`, `category`, `reconstructed_problem`, `computed_answer`, `selected_option`, `reason`, `obligation_id`, `parts_solved`.
- `ObligationProof`: `obligation_id`, `content_hash`, `question_id`, `part_id`, `content_version`, `marks`, `status`, `evidence_level`, `backend`, `computed`, `claimed`, `detail`, `elapsed_ms`, `proof_token`, `verified_answer_expr`, `object_valid`.
- `StudentAnswerEvalResponse`: `question_id`, `part_id`, `obligation_id`, `status`, `marks_awarded`, `marks_possible`, `feedback`, `backends[]`.

---

## 6. Immutable Registry & Grading Security

- `engine/src/mie/service/safe_cas.py`: AST-safe CAS sanitizer + server-side `VerifiedQuestionRegistry` (blocks overwriting verified versions and never trusts client-supplied reference answers/marks).
- `engine/src/mie/archimedes/registry.py`: `PersistentVerifiedRegistry` (SQLite persistence).
- `mie.archimedes.kernel.verify_proof_token(proof)`: verifies HMAC-SHA256 integrity tag so forged `status="verified"` records are rejected.

---

## 7. TITAN-KI Difficulty Model & Evaluation Record

- Script: `engine/benchmarks/bench_titan_ki_loyo_v2.py`
- Output: `engine/tmp-bench/titan_ki_loyo_v2_report.json` (gitignored/local artifact; reproducible by running the script).
- Source dataset SHA-256: `9efa3aa547c85b5b4472f3623019df9edd69d33ed1d4965f1195e473e9d7b458` (`D:\workshop\vce-titan-ei\titan_ki\data\difficulty_evidence.json`).
- Counts: `397` total MM items, `395` usable, `2` excluded (`2024 Exam 2 Q5a.i`, `2024 Exam 2 Q5a.ii`, both `missing_features`).
- True segments: `mcq=100` (`mc_distractor_shares_desc != None`), `exam1_written=109`, `exam2_er=186`.
- Preprocessing: strict fold-only vocabulary & z-score standardization; zero post-exam inputs.

| Subset | Model | LOYO `r` / `MAE` | T2025 `r` / `MAE` |
|---|---|---:|---:|
| `mcq_only` (`n=100`) | `position` | `+0.5596` / `0.1166` | `+0.7057` / `0.1139` |
| `mcq_only` (`n=100`) | `content` | `+0.0117` / `0.1753` | `-0.1385` / `0.1856` |
| `exam1_written` (`n=109`) | `position` | `+0.4235` / `0.1656` | `+0.5797` / `0.1520` |
| `exam1_written` (`n=109`) | `content` | `+0.3852` / `0.1667` | `+0.4248` / `0.1907` |
| `exam2_er` (`n=186`) | `position` | `+0.2611` / `0.1959` | `+0.2585` / `0.1777` |
| `exam2_er` (`n=186`) | `content` | `+0.5496` / `0.1633` | `+0.4522` / `0.1630` |
| `exam2_er` (`n=186`) | `content+pos+exam` | `+0.5640` / `0.1615` | `+0.4614` / `0.1639` |
| `joint_all` (`n=395`) | `content+pos+exam` | `+0.4972` / `0.1559` | `+0.4566` / `0.1541` |

---

## 8. Setup, Dependency Lock & Verification

- Python: `>=3.12` (local venv: `engine\.venv`, Python `3.13.18`).
- Manifest: `engine/pyproject.toml`
- Frozen dependency lock: `engine/requirements.handoff.lock.txt` (`47` packages via `uv pip freeze`).
- Verify locally:
```powershell
Set-Location "D:\workshop\vce-math-intelligence\engine"
.\.venv\Scripts\ruff.exe check src/mie/archimedes src/mie/service tests/test_archimedes_kernel.py benchmarks/bench_titan_ki_loyo_v2.py
.\.venv\Scripts\pytest.exe tests/test_archimedes_kernel.py tests/test_math_service_v1.py tests/test_structured_math_executor.py tests/test_convergence_final_integration.py tests/test_convergence_architecture.py -q
```
- Latest recorded verification: **`ruff check`: All checks passed**; core pytest suites (`test_archimedes_kernel.py`, `test_math_service_v1.py`, `test_structured_math_executor.py`, `test_convergence_final_integration.py`, `test_convergence_architecture.py`): **`22 passed in 23s`** (exit `0`, 1 Starlette deprecation warning).

---

## 9. Known Issues & Incomplete Capabilities

1. **General student-facing NL math parsing is incomplete** — `student_bridge.py` covers bounded structured phrasing families and abstains honestly on open-ended Extended Response questions; no local math LLM is installed.
2. **Maxima & STACK/goemaxima are not installed** locally (Windows NSIS UAC requirement).
3. **MCQ content-only difficulty model has no reliable predictive signal yet** (`LOYO r=+0.0117`) — position is intentionally excluded from `estimate_difficulty` for MCQ.
4. **Paper 401** (`%LOCALAPPDATA%\ATHENA-Olympus\methods-01\401\`) is a **development diagnostic set only**, not an unseen blind evaluation.
5. **Unseen 120-mark live exam acceptance** remains pending end-to-end integration under Claude's sole lead.
6. **Hardware/governance constraints**: keep CPU/GPU cap `<=85%`, zero paid APIs, zero uploads of protected exam data, do not merge `main`, keep **`Production Status: HOLD`**.
