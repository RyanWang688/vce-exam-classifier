# ADR-016: SAPIENCE Cognitive Mathematical Reasoning, Visual Evidence Boundaries, TITAN `f631fd6` Governance & ATHENA Isolated Blind Solve

- **Status**: Accepted (`Operation NEXUS — Phase VI: SAPIENCE`)
- **Date**: 2026-12-14
- **Branch**: `feature/mathematical-intelligence-engine`
- **Production Gate**: **HOLD** (research/verification architecture only; not cleared for production auto-publication)

## 1. Context & Problem Statement

After Phase V-B (`df6c7c72bc2b766f54df977d504b8ee000bcbe3a`), the VCE Mathematical Intelligence Engine achieved strong engineering integrity, formula parsing, retrieval infrastructure, and local verification (`2,100/2,100` regression cases, `14/14` security blocks, `95.08%` coverage), yet blind/unseen whole-question solving revealed fundamental structural limits:

1. **Fixed `GoalKind` Exhaustion**: `WholeQuestionSolverOrchestrator` dispatched exclusively from finite `GoalKind` classification rules in `QuestionStructureExtractor`. Real VCE questions involving parameter-regime classification (2x2 linear determinant/augmented ratios), polynomial factor/remainder side conditions, nested function composition (`f(f(x))`, `g(f(x))`), second-order boundary value problems, monotonic turning-point domain restriction, or equation inversion with extraneous logarithmic/radical branch filtering fell into `GoalKind.UNSUPPORTED` or triggered naive single-rule heuristics (such as first-order ODE integration misfiring on `f''(x) = 6x`).
2. **Untyped & Fragile String Normalization**: Upstream Word OMML outputs from TITAN HYPERION (`b{x}^{3}`, `{W}_{2}(t)`, `2\log_{e}(x)`) needed structural parser repair before symbolic analysis.
3. **Trusted Knowledge Governance & Accounting Gaps**: Upstream `titan-evidence/v1` `known_defect` status and unknown `dataset.set` splits needed fail-closed enforcement, `PedagogicalMathService.retrieve_by_math_intent` leaked `DEV_DIAGNOSTIC` tier records (`include_dev_diagnostic=True`), and `CorpusRelationshipGraph.structural_links` remained hard-coded to `0`.
4. **ATHENA Blind-Solve Boundary Missing End-to-End**: ATHENA (`athena-student-document-v1`) needed an answer-isolated service endpoint (`POST /v1/pedagogical/blind-solve`) guaranteeing zero retrieval, zero author/seed leakage (`extra="forbid"`), and cryptographic prediction freezing prior to external comparison.

## 2. Architectural Decisions

### 2.1 SAPIENCE Cognitive Mathematical World Model & Composable Theorem Library (`engine/src/mie/sapience/`)

Rather than adding ad-hoc `if/elif` branches inside `WholeQuestionSolverOrchestrator`, Phase VI introduces an explicit state-and-theorem cognitive architecture under `engine/src/mie/sapience/`:

- **`world_model.py`**:
  - `AnonymousStudentProblem` (`ConfigDict(extra="forbid")`): Answer-isolated student-visible problem schema rejecting any unexpected author/ground-truth keys at validation time.
  - `VisualMathEvidence`: Explicit, schema-verified geometric/diagram constraint container (`points`, `x_intercepts`, `y_intercept`, `vertical_asymptotes`, `horizontal_asymptotes`, `shaded_intervals`, `discrete_table`, `notes`, `source_verified`).
  - `MathProblemState`, `ProblemTarget`, `DerivedFact`, `SapienceSolveResult`: Mutable proof-state world model carrying parsed equations, inequalities, variable bindings, provenance-tagged `DerivedFact` objects, alternative-path traces, and explicit `verification_certificate` entries.
  - `ProblemStateBuilder`: Decomposes student prompts and `sub_parts` into multi-tag `ProblemTarget` intents (`factor_theorem`, `express_in_terms_of`, `inverse_analysis`, `parametric_linear_regime`, `function_composition`, `maximal_domain`, `visual_reasoning`) alongside structural IR.
- **`knowledge.py` (`TheoremLibrary`, `ExecutableTheorem`)**:
  - Encapsulates mathematical capabilities as modular, inspectable, priority-ordered `ExecutableTheorem` units supporting **causal theorem ablation** (`disabled_theorems`):
    1. `THM_VISUAL_EVIDENCE_CONSTRAINTS` — Converts verified PMF tables, shaded definite-integral intervals, and curve coordinates/intercepts into symbolic equations.
    2. `THM_FACTOR_REMAINDER` — Extracts linear divisor roots, enforces $P(r) = 0$, and filters excluded parameter values (`a > 0`, `a \neq 0`).
    3. `THM_EQUATION_INVERSION_FILTERED` — Solves bivariate equations (logarithmic/radical/algebraic) for target variables while discarding branches violating operator domains.
    4. `THM_FUNCTION_COMPOSITION_CLOSURE` — Composes nested functions symbolicaly (`f(g(x)) = c` equations and `g(f(x))` expansions) while checking inner and outer domains.
    5. `THM_PARAMETRIC_LINEAR_REGIME` — Evaluates 2x2 symbolic matrix determinants and augmented matrix rank/consistency conditions for unique, zero, and infinite solution regimes.
    6. `THM_DOMAIN_FROM_OPERATORS` — Walks SymPy expression trees (`log`, even roots `Pow`, negative exponents) to intersect real-domain constraints via `sp.solveset`.
    7. `THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION` — Integrates 1st- and 2nd-order boundary value problems with exact symbolic differentiation and boundary condition checking.
    8. `THM_MONOTONIC_RESTRICTED_INVERSE` — Computes critical points from $f'(x) = 0$ to identify maximal one-to-one intervals `[a, \infty)` / `(-\infty, b]` or select valid interval/endpoint MC options.
    9. `THM_ORCHESTRATED_BASE_THEOREMS` — Wraps verified V-B `WholeQuestionSolverOrchestrator` skills with applicability guards (e.g., blocking 1st-order ODE collision on `f''`, blocking `SOLVE_INEQUALITY` distraction on composition equations, blocking blind `\mathbb{R}` fallback when log/radical/rational syntax is present).
    10. `THM_MC_COUNTEREXAMPLE_ELIMINATION` — Direct back-substitution and domain falsification across MC options `A..E`, strictly abstaining whenever `>1` valid candidate survives.
- **`reasoner.py` (`SapienceReasoner`)**:
  - Executes up to 2 applicable theorems per target, performs symbolic equivalence cross-checking (unwrapping single-variable/function `f(x)=` LHS forms cleanly), rejects conflicting theorem outputs (`failed_verification`), checks `VisualMathEvidence` provenance, and abstains fail-closed whenever evidence is corrupted or insufficient.

### 2.2 Visual Mathematical Intelligence Boundary

- `SapienceReasoner.solve` enforces a mandatory boundary: if `requires_visual_context` is set (`has_figure=True` / diagram dependence), solving **must abstain fail-closed** unless `VisualMathEvidence` is explicitly attached **and** `source_verified=True`. NEXUS never fabricates missing diagram coordinates.

### 2.3 TITAN `f631fd6` Convergence & Trusted Knowledge Governance

- **Word OMML & Piecewise Parsing (`latex_parser.py`)**: Fixed braced base/product handling (`b{x}^{3} -> b*x**3`, `{W}_{2}(t) -> W_2(t)`) alongside `2\log_{e}(x)` and piecewise `cases` blocks.
- **`titan-evidence/v1` Quarantine & `CURATED_SEARCH` Isolation (`schemas.py`, `claude_contract.py`, `admission.py`, `pedagogical.py`)**:
  - Unknown `dataset.set` values raise `DatasetLeakageError` fail-closed.
  - Records carrying `evidence.question == "known_defect"` are assigned `UsagePermissionTier.DEV_DIAGNOSTIC` and `retrievable=False`.
  - `PedagogicalMathService.retrieve_by_math_intent` sets `include_dev_diagnostic=False`, preventing `known_defect` or syntactically damaged records from leaking into curated teaching retrieval.
- **Native `evidence-slice/v1` Loader (`titan_sync.py`)**: Added `load_titan_evidence_slice_v1` with split-isolation enforcement and zero fabrication of missing formula-level `source_ids`.
- **Graph Accounting (`dedupe.py`)**: Fixed `CorpusRelationshipGraph.structural_links` to tally actual `STRUCTURAL_SIMILARITY` edges.

### 2.4 ATHENA Isolated Blind-Solve Coordinator (`service/blind_coordinator.py`, `api/app.py`)

- Added `IsolatedBlindSolveCoordinator` supporting `nexus-blind-solve/v1` and `athena-student-document-v1` payloads (`BlindSolveRequest` with `ConfigDict(extra="forbid")`), rejecting `author_answer`, `mark_scheme`, seeds, or internal keys (`ValidationError` / HTTP `422`).
- Instantiates a fresh stateless `SapienceReasoner()` per problem with zero retrieval client (`retrieval_calls_during_solve == 0`), records `IsolationAttestation`, computes canonical `input_sha256` and reproducible `prediction_sha256` (`compute_prediction_sha256`), and writes frozen JSON manifests prior to any external author-answer comparison.
- Exposed via `PedagogicalMathService.blind_solve_student_document` and `POST /v1/pedagogical/blind-solve` (documented in `docs/contracts/nexus-blind-solve-v1.md`).

## 3. Consequences & Remaining Risks

- **Positive**: Clean separation between compositional mathematical knowledge (`TheoremLibrary`) and search/verification (`SapienceReasoner`); measurable causal ablation drops when theorems are disabled; strict data isolation and upstream defect quarantine.
- **Residual Risks**: Exact `base72` snapshots were removed externally (`BLOCKED` for byte-identical legacy re-run; evaluated on `apex3-dev` overlap instead); ATHENA `apex-athena-96aac03` (`33` student-visible items) contains no author answer key, so isolated predictions are frozen and hash-attested while external grading awaits ATHENA coordinator comparison; general natural-language math synthesis (`solve_parameter`, probability word-problem translation, multi-part extended optimization) still triggers conservative abstention rather than guessing.
- **Production Status**: Remains **HOLD** pending full blind external evaluation, teacher review, and end-to-end ATHENA graded verification.
