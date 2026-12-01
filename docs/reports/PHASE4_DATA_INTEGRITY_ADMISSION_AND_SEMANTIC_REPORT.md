# Phase IV Engineering Report: P0 Data Integrity Intervention, Evidence-Driven Admission & Mathematical Semantic Intelligence

- **Repository / Worktree**: `D:\workshop\vce-math-intelligence` (branch `feature/mathematical-intelligence-engine`, base commit `2725e78`)
- **Upstream Cross-Engine Corpus**: `D:\workshop\vce-bank\contract-r45.jsonl` (`SHA256: 44052073a2c8ac66a078c069f92b0b79db71c7fb2d31bfa7adaa35859e3793bb`, parser commit `586b33c`, split `split-2026-12-01-v4.json`, read-only upstream repo `D:\workshop\vce-exam-classifier` at `8f3047d`)
- **Quality Gates (Verified on Final Code)**:
  - `ruff check src tests benchmarks`: **`All checks passed!`**
  - `pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing`: **`47 passed, 0 failed`**, **`95.07%`** line coverage across `7,610` statements (`src/mie/`)
  - Claude Cross-Engine Contract Check (`D:\workshop\vce-exam-classifier\tools\corpus\contract_compat.py`): **Exit `0`, `5 / 5 PASS`** (`10,893 / 10,893` records accepted, `0` duplicates skipped, `0` missing, `0` provenance lost)

---

## 1. Executive Summary & 5-Tier Verification Matrix

Phase IV resolved a P0 cross-engine data integrity collapse in which the legacy `ingest_claude_bank_export` pipeline dropped **85.27% (`7,973 / 9,350`)** of `dev` questions as false duplicates, decoupled raw extraction confidence from fail-closed evidence-driven admission (`admission-v1.0`), established formula-level evidence chains (`FormulaEvidenceRecord`) with unified A–G error attribution, scaled clean mathematical semantic IR (`CanonicalMathIR`) and retrieval (`100k P95 = 98.00–113.36 ms`, `Recall@10 = 0.94`), and verified four-subject VCAA assessment synthesis with independent solver double-checking.

| Subsystem / Capability | Implemented | Offline Unit/Int Tested | Simulated Env Tested | Independent Real Data Verified (Split v4 `dev`) | Production Acceptance Status |
|---|---|---|---|---|---|
| P0-A Six-Relationship Identity & `IngestionReconciliationLedger` | Yes ([dedupe.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/dedupe.py), [reconciliation.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/reconciliation.py)) | Yes ([test_phase4_p0_data_integrity_and_admission.py](file:///D:/workshop/vce-math-intelligence/engine/tests/test_phase4_p0_data_integrity_and_admission.py)) | Yes (order permutation, concurrency, restart) | **Yes**: `10,893 / 10,893` persisted in SQLite (`0` dropped, `0` provenance lost), 11-slice hard dedupe `94.70%` (`125 / 132`) | **Ready for Staging** (pending real `source_fidelity` verification upstream) |
| P0-B Evidence-Driven Admission & Consumer Security (`admission-v1.0`) | Yes ([admission.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/admission.py), [schemas.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/schemas.py)) | Yes (`12 / 12` vectors) | Yes (`TestClient` API, `AIGateway`, revocation) | **Yes**: Fail-closed verified on `10,893` real records (`rag_admitted = 0` while `source_fidelity = not_verified`) | **Ready** (strict fail-closed blocking works as designed) |
| Contract v1.0 / v1.1 + Bank v2 Bidirectional Adapter | Yes ([claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py)) | Yes (`v1.0`, `v1.1`, `v2`, `v1.9` rejected) | Yes (`contract_compat.py`) | **Yes**: `contract_compat.py` `5 / 5 PASS` on `contract-r45.jsonl` | **Ready** |
| Mathematical Semantic IR (`CanonicalMathIR`) & Verification | Yes ([math_semantic/](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic), [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py)) | Yes (`50,000` stress + `2,100` math suite) | Yes (`ProcessPool` sandbox, `14 / 14` attacks blocked) | **Yes**: `5,600` unique `dev` VCE formulas (`57.07%` valid parse, `100.0%` Content MathML round-trip on parsed, `0` false-positive bad proofs) | **Offline Verified** (OCR/font corruption in `38%`+ upstream docs caps raw parse rate) |
| Formula Evidence Chain & Unified A–G Error Attribution | Yes ([attribution.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/attribution.py)) | Yes (Categories A–G unit tests) | Yes | **Yes**: `90,936` formula records stored; `5,600` unique dev formulas & `49+12` `formula-review-2026-12-02.json` attributed (`38 A`, `16 B`, `7` clean) | **Diagnostic Ready** (`raw_source="none"` upstream currently limits OMML telemetry) |
| Query-Adaptive Hybrid Math Retrieval + FTS5 Optimization | Yes ([engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/engine.py), [storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py)) | Yes (security contexts & revocation) | Yes (`25k` & `100k` 50-template confounders) | **Yes**: Clean Split v4 `dev` `8,603` items (`MRR = 0.8875`, `P95 = 19.45–21.46 ms`); `100k P95 = 98.00–113.36 ms`, `Recall@10 = 0.94` | **Performance Ready** (requires annotated Q&A benchmarks beyond lexical/AST queries) |
| 4-Subject VCAA Assessment Generation & Independent Solver | Yes ([compositional.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/generation/compositional.py), [assembler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/exam_assembler/assembler.py)) | Yes (`100%` compositional coverage) | Yes (`MM, SM, GM, FM` exam booklets, `MockProvider` A/B) | **N/A** (pure synthetic generation; `real_teacher_approved = False`, `live_api_authorized = False`) | **NOT Production-Accepted** (0 real human teacher reviews; 0 live Gemini API evaluations) |

> [!IMPORTANT]
> **Epistemic Honesty Disclosures**:
> - `0 / 10,893` records in `contract-r45.jsonl` currently have `verification.source_fidelity.status == "verified"`, so **0** external records are admitted into `GENERATION_RAG` (`admitted_for_generation = False` across all `10,893` rows).
> - `0` real human VCE teacher clinical reviews have been executed (`real_teacher_approved = False` across all assembled papers).
> - `0` live external LLM API calls were executed (`MIE_ALLOW_GEMINI_FREE_API` and `MIE_ALLOW_PAID_API` unset).

---

## 2. P0-A Forensic Reproduction & 5 Compounding Root Causes

Reproducing the pre-intervention `QuestionDeduplicator` + `ingest_claude_bank_export` on `contract-r45.jsonl` (`dev`, `n = 9,350`, `task-1757`) yielded **`1,377` kept vs `7,973` dropped (`85.27%` false drop rate)**: `template_clone_skeleton = 7,781`, `near_duplicate_text = 147`, and `exact_content_hash = 45`. Five compounding defects caused this collapse:

1. **The `# # # #` 1-Shingle Black Hole + Asymmetric `min`-Containment (`7,638 / 9,350 = 81.69%`)**:
   - The legacy `skeleton_shingles` stripped `\cmd` LaTeX macros and masked digits/single letters to `#`. Record `754ab485a4ba:Section A:20` (heavy OCR symbol fragmentation) collapsed to a **single** 4-token shingle `{'# # # #'}`.
   - `QuestionDeduplicator.check` verified `len(c_sk) >= 6` only on the incoming candidate, then evaluated `len(c_sk & m_sk) / min(len(c_sk), len(m_sk)) >= 0.72`. Dividing by `len(m_sk) = 1` produced `1 / 1 = 1.0 >= 0.72` against every math question containing `# # # #`, swallowing `7,638` unrelated questions.
2. **Boilerplate Prefix/Footer & SACE Archive Pollution (`skel = 0.8158`)**:
   - Independently reproduced Claude's exact documented false pair `2d28e68ab40f:-:10` vs `2d28e68ab40f:-:6` (`unsupported:sace`): legacy `skel_sim = 0.8158` (`31 / 38` overlapping shingles), `txt_sim = 0.551`, `ast_sim = 0.0`. Both carried long shared SACE answer-booklet footer instructions (`"You may write on this page if you need more space..."`) while `unsupported:sace` items were mixed directly into the active pool.
3. **Unreadable Placeholders & Empty Strings**:
   - Placeholder record `6b289a3b81c1:Section A:1` (`"[EQUATION OR OBJECT: unreadable]"`) absorbed `85` unrelated questions; empty stem record `823cfd50c9a1:-:22` absorbed `30` empty archive records via identical empty SHA-256 content hashes.
4. **Vacuous `c_ast` Guard**:
   - `VceBankAdapter` / contract conversion left `q.math_expressions = []`, making `not c_ast` evaluate `True` and completely bypassing the structural formula overlap requirement (`ast_jac = 0.0`).
5. **Order-Dependent Destructive `continue` + `O(N^2)` Linear Scan**:
   - Dropping duplicates mid-loop before persistence made survivorship sensitive to file iteration order (`~92 s` for `9,350` items) and destroyed paper/year/split provenance.

---

## 3. Summary of Architectural Decision Records (ADR-006 – ADR-009)

- [ADR-006: Canonical Mathematical Semantic IR](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-006-mathematical-semantic-ir.md): Unified typed AST/IR (`CanonicalMathIR`) bridging LaTeX, SymPy, and Content MathML v2 (`codecs.py`) with normalized structural hashes (`structural_hash`), domain retention, and diagnostic categories.
- [ADR-007: Query-Adaptive Hybrid Mathematical Retrieval](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-007-query-adaptive-math-retrieval.md): Intent routing (`FORMULA_STRUCTURAL` vs `CONCEPT_METHOD`), FTS5 BM25 + inverted `ast:*`/`ir:*` structural tags + VCAA Knowledge Graph + Dense SVD fused via RRF, core-term coverage gating, polarity vetoes, and configurable MMR (`diversity_lambda`).
- [ADR-008: Question Identity, Reconciliation Ledger & Six-Relationship Graph](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-008-question-identity-reconciliation-and-deduplication.md): Strict non-destructive ingestion (`0%` false deletion), canonical-ID deterministic order-invariant clustering (`CorpusRelationshipAnalyzer`), six explicit identity/similarity concepts, and persistent `IngestionReconciliationLedger` conservation.
- [ADR-009: Evidence-Driven Admission Policy & Contract v1.0/v1.1 Interoperability](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-009-evidence-driven-admission-and-contract-v1-1.md): Decoupling `extraction_confidence` / `kb_eligible` from `VerificationEvidenceBundle` (`9` dimensions), 8 `UsagePermissionTier` states, fail-closed consumer gates, and bidirectional Contract v1.0/v1.1/Bank v2 handling.

---

## 4. Six-Relationship Question Identity Architecture

Implemented in [dedupe.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/dedupe.py) and [schemas.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/schemas.py):

1. **`RecordIdentity`**: Preserves every unique `record_id` + `document.sha256` + `split_set` in SQLite; never overwrites or deletes records across papers/years.
2. **`ExactDuplicate` (`QuestionRelationshipType.EXACT_DUPLICATE`)**: Order-invariant verbatim equivalence over substantive stems (`is_substantive_for_identity`), deterministic smallest canonical representative, storing bidirectional provenance links.
3. **`NearDuplicate` (`QuestionRelationshipType.NEAR_DUPLICATE`)**: Symmetric Jaccard over normalized math-aware shingles (`skeleton_shingles` after `strip_exam_boilerplate_for_comparison` and option label stripping) + numeric literal overlap + operator motif alignment + balanced length ratio.
4. **`StructuralSimilarity` (`QuestionRelationshipType.STRUCTURAL_SIMILAR`)**: Shared `CanonicalMathIR` operator/formula topology even when numerical parameters or text framing differ.
5. **`TemplateFamily` (`QuestionRelationshipType.TEMPLATE_FAMILY`)**: Groups parameterized variants (`3_same_template_param_diff`) via structural skeletons while preserving **every variant as an independent educational record**.
6. **`OriginalityAssessment` (`assess_generation_originality`)**: Prevents newly generated questions from verbatim copying reference items without mutating stored bank items.

---

## 5. Persistent SQLite Conservation & Schema Migration v3

[storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py) implements reversible `SchemaMigration(version=3, name="reconciliation_relationships_admission_and_formula_evidence")` adding admission/evidence columns to `questions` plus four indexed ledger tables:
- `ingestion_ledger`: Tracks all 11 non-mutually-exclusive state dimensions (`received`, `contract_valid`, `stored_in_db`, `fts_indexed`, `archive_only`, `quarantined`, `retrievable`, `admitted_for_generation`, `duplicate_of`, `relationship_edge_count`, `formula_count`) in [reconciliation.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/reconciliation.py) with `reconcile_run()` asserting `received == stored == archive_only + non_archive`.
- `question_relationships`: Persists non-destructive deduplication and family edges with similarity scores and canonical representative IDs.
- `formula_evidence_records` & `formula_error_attributions`: Persist formula-level provenance (`raw_source`, `conversion_loss_flags`, `structural_hash`) and Unified A–G fault classifications.
- **FTS5 Eligibility Gate & Batched Safety**: `is_fts_eligible()` excludes `archive_only`, non-VCE (`unsupported:sace`, `non_exam:report`), sealed splits, and `rejected` items, purges stale FTS5 rows on revocation, and batches SQL `IN (...)` lookups in chunks of `<= 800` parameters (SQLite `SQLITE_MAX_VARIABLE_NUMBER` safe).

---

## 6. Before / After Comparison on `contract-r45.jsonl`

Measured directly against `D:\workshop\vce-bank\contract-r45.jsonl` (`10,893` total = `9,350 dev` + `1,543 val`) via [bench_phase4_p0_p2_integrated.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_phase4_p0_p2_integrated.py):

| Metric | Legacy Pre-Intervention (`dev` only) | Phase IV New Pipeline (`dev`, `n=9,350`) | Phase IV Full (`dev + val`, `n=10,893`) |
|---|---|---|---|
| Accepted & Persisted in SQLite | `1,377` (`14.73%`) | **`9,350 / 9,350` (`100.0%`)** | **`10,893 / 10,893` (`100.0%`)** |
| False Deduplication Drops | `7,973` (`85.27%`) | **`0` (`0.0%`)** | **`0` (`0.0%`)** |
| Provenance Lost | `7,973` records lost | **`0`** | **`0`** |
| Non-Destructive Relationship Edges | Destructive drop | `192` exact + `109` near + `114` template families + `53` structural links | **`550`** total relationship edges stored in SQLite |
| `archive_only` Classified (`SACE` / `reports` / empty) | Mixed into active index | `438` | **`497`** (`438 dev` + `59 val`) |
| FTS5 Searchable Rows (`is_fts_eligible`) | Polluted | `8,912` (`vce` non-archive `dev`) | **`10,396`** (`10,893 - 497`) |
| `GENERATION_RAG` Admitted (`admitted_for_generation`) | Uncontrolled hints | **`0`** (all `source_fidelity != "verified"`) | **`0`** (usage tiers: `7,618` `pending_human_review`, `2,778` `dev_diagnostic`, `497` `archive_only`) |
| Formula Evidence Rows Persisted | `0` | — | **`90,936`** rows |
| Order Invariance (Forward vs Reversed) | Order-dependent | **`True`** (`exact`, `near`, `template_families`, `canonical_reps` identical) | Verified |
| Idempotent Re-import (`1,000`-rec 2nd pass) | Not guaranteed | — | **`10,893`** exact SQLite rows (`+0` extra) |
| Ingest Wall Time & Peak RSS | `~92 s` (`dev` only) | `56.68 s` (`dev`) | `67.03 s` (`dev + val`), RSS `1124.13 MB` |
| Claude Official `contract_compat.py` | — | — | **Exit `0` — `5 / 5 PASS`** |

---

## 7. Independent `dev`-Only 11-Slice Hard Deduplication Evaluation

Constructed in `run_dev_only_hard_dedupe_eval` using real Split v4 `dev` VCE & archive records (`n = 132` pairs across 11 balanced slices of `12` pairs each; Slices 1, 4, 5, 7, 8, 10, 11 use pure unmodified real `dev` pairs; Slices 2, 3, 6, 9 apply controlled single-factor perturbations on real `dev` items):

| Metrics Summary | Value |
|---|---|
| Total Evaluated Pairs | `132` (`11 × 12`) |
| Overall Decision Accuracy | **`94.70%`** (`125 / 132`, Wilson 95% CI: `[89.46%, 97.41%]`) |
| Exact Duplicate Precision / Recall | `0.8000` / `1.0000` |
| Near Duplicate Precision / Recall | `0.9000` / `0.7500` |
| False Merge Rate | `3.03%` (`4 / 132`) |
| **False Deletion Rate** | **`0.00%`** (`0 / 132` — non-destructive design retains 100%) |

Per-slice breakdown (`n = 12` per slice):
- `1_exact_reprint` (real `dev` multi-paper reprints): `12 / 12` (`0` false merge)
- `2_formatting_variant` (controlled whitespace/macro norm): `9 / 12` (`0` false merge; 3 classified below near threshold)
- `3_same_template_param_diff` (controlled parameter change): `11 / 12` (`1` false merge)
- `4_same_topic_diff_problem` (real `dev`): `12 / 12` (`0` false merge)
- `5_same_formula_diff_target` (real `dev`): `12 / 12` (`0` false merge)
- `6_diff_domain_constraint` (controlled domain change): `10 / 12` (`2` false merges)
- `7_similar_stem_diff_visual` (real `dev` `"shown below"`): `12 / 12` (`0` false merge)
- `8_similar_stem_diff_options` (real `dev` MC): `12 / 12` (`0` false merge)
- `9_diff_subparts` (controlled split parts): `11 / 12` (`1` false merge)
- `10_diff_math_constraints` (real `dev` probability): `12 / 12` (`0` false merge)
- `11_boilerplate_blackhole_hard_neg` (real `dev` OCR/SACE traps vs MM): `12 / 12` (`0` false merge)

---

## 8. P0-B Evidence-Driven Admission Policy (`admission-v1.0`)

`EvidenceDrivenAdmissionPolicy` ([admission.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/admission.py)) decouples upstream `content.confidence` and `quality.kb_eligible` from `VerificationEvidenceBundle`'s 9 independent dimensions (`extraction_confidence`, `warning_free`, `latex_syntax_ok`, `structure_valid`, `source_fidelity`, `semantics_status`, `answers_status`, `teacher_review_status`, `uncertainty_flags`, plus `contract_version`) and assigns one of **8 orthogonal `UsagePermissionTier` levels**:

1. `ARCHIVE_ONLY`: SACE, examiner reports, or empty-text items (`retrievable = False`, `admitted = False`, FTS5-blocked).
2. `DEV_DIAGNOSTIC`: Damaged LaTeX / marks mismatch / invalid contract / failed fidelity on `dev` (`retrievable = False`, `admitted = False`).
3. `PENDING_HUMAN_REVIEW`: Structurally parseable VCE items awaiting source-fidelity audit (`retrievable = True` for `CURATED_SEARCH` diagnostics only, `admitted = False`).
4. `PENDING_SEMANTIC_VERIFICATION`: Source fidelity verified, awaiting symbolic semantic proof.
5. `VERIFIED_MATH_CONTENT`: Both source fidelity and math semantics verified (still blocked from `GENERATION_RAG` until answers verified).
6. `VERIFIED_ANSWERS`: `val`-split verified items (`VAL_EVALUATION` permitted, strictly blocked from `GENERATION_RAG`).
7. `HIGH_TRUST_GENERATION_REF`: `dev`/`production` + VCE + verified source fidelity + verified semantics + verified answers (`admitted_for_generation = True`).
8. `TEACHER_APPROVED_CURATED`: Elevated with `teacher_review_status == "verified"`.

---

## 9. Consumer-End Security Verification (`12 / 12` Attack & Edge Vectors)

Verified deterministically in `run_p0b_12_security_vectors()` inside [bench_phase4_p0_p2_integrated.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_phase4_p0_p2_integrated.py) and [test_phase4_p0_data_integrity_and_admission.py](file:///D:/workshop/vce-math-intelligence/engine/tests/test_phase4_p0_data_integrity_and_admission.py):

| Vector | Attack / Edge Scenario | Observed Result |
|---|---|---|
| `v01` | Forged `confidence=0.99` + `kb_eligible=True` + attached answers without `source_fidelity` | **PASS** — Quarantined as `RAW_PARSED`, `admitted=False` |
| `v02` | Unknown contract minor version (`question-record/v1.9`) even with verified fields | **PASS** — Fail closed (`retrievable=False`, `admitted=False`) |
| `v03` | Post-hoc verified answers without `source_fidelity == "verified"` | **PASS** — Blocked from `GENERATION_RAG` |
| `v04` | Genuine verified `dev` VCE record | **PASS** — Admitted as `AUTO_VERIFIED` (`admitted=True`) |
| `v05` | Genuine verified `val` VCE record | **PASS** — Allowed in `VAL_EVALUATION`, blocked from `GENERATION_RAG` |
| `v06` | `unsupported:sace` & `non_exam:report` archive records | **PASS** — `ARCHIVE_ONLY`, excluded from FTS5 & `CURATED_SEARCH` |
| `v07` | Sealed `holdout` / `blind_vcaa` split on ingest & retrieval | **PASS** — Raises `DatasetLeakageError` |
| `v08` | Live source-fidelity revocation (`verified` -> `failed`) | **PASS** — `sync_question()` bumps `index_epoch`, purges FTS5 & `GENERATION_RAG` immediately |
| `v09` | Legacy Contract v1.0 missing `verification` block | **PASS** — Fails closed (`admitted=False`) |
| `v10` | `AutonomousGenerationPipeline` Stage 3 RAG query after quarantine/revocation | **PASS** — `Retrieved 0 reference exemplars`, zero leak |
| `v11` | FastAPI `POST /v1/questions/search` (`CURATED_SEARCH`) | **PASS** — Excludes `archive_only`, `unkver`, and `val` rows |
| `v12` | `AIGateway._build_fingerprint` cache key binding | **PASS** — Embeds `"policy_version": "admission-v1.0"` inside SHA-256 `prompt_spec_hash` |

---

## 10. Section 6 Historical Metric Blast-Radius Audit

| Historical Phase I–IV Metric / Artifact | Root Pipeline Path | Impact Assessment | Status After Phase IV |
|---|---|---|---|
| `bench_math_2000.py` (`2,100` symbolic + `14` adversarial) | Standalone symbolic verification engine | **Unaffected** (`0` dependency on bank ingest/dedupe) | **Valid & Re-verified** (`2,100 / 2,100`, `14 / 14` blocked) |
| `50,000` Synthetic Formula Stress (`bench_phase4_math_5000_50000.py`) | Standalone synthetic expressions | **Unaffected** | **Valid & Re-verified** (`50,000 / 50,000` parse, `0` false-positive bad proofs) |
| `CompositionalQuestionGenerator` & 4-Subject VCAA Assembly | Zero-bank local parametric/compositional synthesis | **Unaffected** | **Valid & Re-verified** (`MM, SM, GM, FM` `6 / 6` exams pass, `1.0` solver) |
| Multi-Tenant / Budget / Quota / Tamper Audit Chain Tests | Core gateway/API/security modules | **Unaffected** | **Valid & Re-verified** (`pytest` `47 / 47`) |
| Legacy `ingest_claude_bank_export` Corpus Retention | Pre-Phase IV `QuestionDeduplicator` | **Severely Impacted (`85.27%` false drop)** | **Fixed & Replaced** (`10,893 / 10,893` `0%` loss) |
| Previous Phase III / Early Phase IV Real-Corpus Formula & Retrieval Audits (`_load_real_dev_val`) | Loaded obsolete `split-2026-12-01-v2.json` (`run2..6`), mixed `dev + val` (`8,610` items), included `SACE`/reports | **Superseded / Invalidated by Split v4 & Cleanliness Mandate** (did not suffer the 85% dedupe drop, but violated `dev`-only & non-VCE separation) | **Re-evaluated cleanly on Split v4 `dev`-only VCE (`contract-r45.jsonl`)** |

---

## 11. Contract v1.0 / v1.1 + Bank v2 Bidirectional Interoperability

[claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py) and `EvidenceDrivenAdmissionPolicy.validate_contract_header` accept `question-record/v1` (minor `None`, `0`, `1`), `vce-question-bank`, and `legacy-bank/v2` while rejecting unknown contract versions (e.g., minor `9`) fail-closed.
- **Note from Cross-Engine `contract_compat.py` PASS 4**: Claude's upstream exporter flags `1,731` additional LaTeX damage warnings (`we flagged, MIE sees no damage`) using document-level heuristics not yet present in `has_damaged_latex_syntax`; however, PASS 3 (`MIE never admits what our gate flags: none`) confirms zero admission disagreements because MIE's `EvidenceDrivenAdmissionPolicy` still blocks every record lacking `source_fidelity.status == "verified"`.

---

## 12. CanonicalMathIR / MathAST & Content MathML / OMML Semantic Representation

[ir.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/ir.py), [parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/parser.py), and [codecs.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/codecs.py) provide unified lowering from LaTeX & OMML to typed `CanonicalMathIR` nodes across 13 observed VCE mathematical object classes (`algebraic_expr: 1,333`, `equation_or_system: 720`, `function_signature_and_rule: 458`, `probability_stat_obj: 108`, `parametric_geometric_obj: 103`, `complex_expr: 73`, `chained_comparison: 69`, `inequality: 66`, `calculus_obj: 63`, `differential_equation: 62`, `trig_expr: 59`, `exp_log_expr: 54`, `matrix_vector_obj: 28` within the `5,600`-formula sample), retaining domain annotations (`97` retained in `5,600` sample) and guaranteeing `100.0%` Content MathML round-trip structural hash equality on parsed formulas.

---

## 13. Cross-Engine Formula-Level Evidence Chain (`FormulaEvidenceRecord`)

Implemented in [schemas.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/schemas.py) and [attribution.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/attribution.py):
- Persisted **`90,936`** formula rows in `formula_evidence_records` during `contract-r45.jsonl` ingestion.
- Preserves `raw_source = "none"` honestly when raw glyph runs or DOCX OMML XML are absent (`"raw_glyph_runs_unavailable"` appended to `conversion_loss_flags` rather than synthesizing fake OMML), and records `"omml_latex_structural_mismatch"` whenever provided OMML XML lowers to a different structural hash than `latex_extracted`.

---

## 14. Unified A–G Structured Error Attribution

`attribute_formula_outcome` classifies failures strictly by **first-fault stage** across Categories `A`–`G` (`A_DOCUMENT_EXTRACTION`, `B_STRUCTURE_FORMAT_CONVERSION`, `C_CONTRACT_SERIALIZATION`, `D_MATH_SEMANTIC_ERROR`, `E_VERIFICATION_LIMITATION`, `F_SOURCE_DOCUMENT_DEFECT`, `G_EVALUATION_ERROR`):

- **On `5,600` Unique Split v4 `dev` VCE Formulas** (`2,404` non-parsed + diagnostics with upstream flags):
  - `A_document_extraction_error`: **`1,091`** (OCR text / unmapped font glyphs)
  - `B_structure_format_conversion_error`: **`1,042`** (unbalanced/broken delimiters, damaged LaTeX)
  - `D_math_semantic_error`: **`847`** (clean extraction/syntax that MIE `CanonicalMathIR` or safety sandbox did not lower)
  - `G_evaluation_error`: **`55`** (non-math prose spans segmented into formula fields)
- **On Claude's Annotated Ground-Truth `formula-review-2026-12-02.json` (`49` flagged + `12` unflagged `dev` sample = `61` total)**:
  - `A_document_extraction_error`: **`38`**
  - `B_structure_format_conversion_error`: **`16`** (`including C00 overline_as_minus`)
  - Clean / no defect (`unflagged_sample` `"none"`): **`7`** (`38 + 16 + 7 = 61 / 61` accounted)

---

## 15. Authentic Split v4 `dev`-Only Formula Evaluation vs. Synthetic Stress

> [!NOTE]
> Real `contract-r45.jsonl` `dev`-only VCE metrics (`0% val`, `0% SACE`, `0% synthetic`) are strictly separated from synthetic stress metrics below.

| Evaluation Cohort | Scope | Total Evaluated | Valid Parsed | Parse Rate (Wilson 95% CI) | Content MathML Round-Trip | Self-Equiv Checked / Proved / False Pos Bad | P95 Latency / Throughput |
|---|---|---|---|---|---|---|---|
| **Split v4 `dev`-Only VCE Formulas** | Real bank (`2,121` distinct structural hashes) | `5,600` | `3,196` | **`57.07%`** (`[55.77%, 58.36%]`) | **`100.0%`** (`3,196 / 3,196`) | `1,200` checked / `674` proved (`526` unverifiable) / **`0` false pos** | **`12.36 ms`** P95 |
| **Phase III `dev`-150 Clean Re-Audit** | Clean `dev` sample (post `verifier.py` bool fix & relational interval guard) | `150` | **`118`** (`78.67%`) | (`14` `semantic_lowering_error`, `18` `malformed_latex_syntax`) | — | — | — |
| **Synthetic Symbolic Stress Suite** | Synthetic `25` template families (`28` structural families, `0%` real bank) | `50,000` | **`50,000`** | **`100.0%`** | **`100.0%`** | `920 / 920` pairs (`1.0000`) / **`0` false pos** | `180.71 s` (**`276.7 expr/s`**) |

*(5,600 dev diagnostic distribution: `valid_parsed: 3,196`, `malformed_latex_syntax: 1,356`, `semantic_lowering_error: 631`, `sandbox_safety_block: 288`, `source_extraction_non_math_artifact: 76`, `ocr_or_font_encoding_corruption: 49`, `unsupported_math_syntax: 4`.)*

---

## 16. Independent Mathematical Verification (`bench_math_2000.py`)

Executed on final code ([bench_math_2000.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_math_2000.py)):
- **Symbolic Suite**: **`2,100 / 2,100`** verified (`100.0%` coverage, **`100.0%`** accuracy, `0` false positives, `0` false negatives).
- **Latency**: `P50 = 9.85 ms`, `P95 = 45.08 ms`, `P99 = 112.88 ms`, `max = 306.58 ms`.
- **Adversarial Input Sandbox**: **`14 / 14`** malicious payloads blocked (`0` code executions); forced-timeout test safely degraded to `unverifiable` (`1` timeout recovered).

---

## 17. Clean Split v4 `dev`-Only Retrieval, `100k` Scale & 4-Subject Exam Generation

### 17.1 Clean Split v4 `dev`-Only & Scale Retrieval Ablation (`bench_phase4_p0_p2_integrated.py`)

*(MMR diversity `lambda=0.80` evaluated separately from pure relevance `lambda=1.0`)*

| Scope & Corpus Size | Mode | Recall@10 | MRR | Hard-Neg Rejection | P50 (ms) | P95 (ms) | P99 (ms) | Build Time / RSS |
|---|---|---|---|---|---|---|---|---|
| **Pure Real Split v4 `dev` VCE** (`8,603`, `0%` synthetic) | `BM25` | `0.6375` | `0.7917` | — | `14.87` | `24.07` | — | `18.43 s` / `1390.91 MB` |
| **Pure Real Split v4 `dev` VCE** (`8,603`, `0%` synthetic) | `Dense-SVD` | `0.5333` | `0.5354` | — | `6.34` | `7.97` | — | — |
| **Pure Real Split v4 `dev` VCE** (`8,603`, `0%` synthetic) | `Phase4-Adaptive-MathIR-NoMMR` | **`0.6458`** | **`0.8875`** | — | `13.81` | `21.46` | — | — |
| **Pure Real Split v4 `dev` VCE** (`8,603`, `0%` synthetic) | `Phase4-Adaptive-MathIR+MMR` | **`0.6458`** | **`0.8875`** | — | `12.22` | **`19.45`** | — | — |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `BM25` | `0.7400` | `0.6833` | `1.0000` | `13.14` | `22.92` | `22.92` | `18.94 s` / `2142.77 MB` |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `Dense-SVD` | `0.5600` | `0.6643` | `0.8900` | `4.89` | `5.71` | `5.71` | — |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `Hybrid-RRF+MMR` | `0.5200` | `0.7475` | `1.0000` | `18.19` | `29.30` | `29.30` | — |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `BM25+MathIR` | `0.8900` | `0.9000` | `1.0000` | `16.92` | `22.63` | `22.63` | — |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `Phase4-Adaptive-MathIR-NoMMR` | **`0.9000`** | **`0.9000`** | **`1.0000`** | `17.04` | `25.42` | `25.42` | — |
| **`25k` Clean `dev` + Confounders** (`25,000`) | `Phase4-Adaptive-MathIR+MMR` | **`0.9000`** | **`0.9000`** | **`1.0000`** | `17.98` | `26.27` | `26.27` | — |
| **`100k` Scale (`100,000`)** | `BM25` | `0.7500` | `0.7600` | `1.0000` | `35.13` | `69.41` | `79.50` | `78.54 s` / `3430.60 MB` |
| **`100k` Scale (`100,000`)** | `Phase4-Adaptive-MathIR-NoMMR` | **`0.9400`** | **`1.0000`** | **`1.0000`** | `57.12` | **`113.36`** | `119.29` | — |
| **`100k` Scale (`100,000`)** | `Phase4-Adaptive-MathIR+MMR` | **`0.9400`** | **`1.0000`** | **`1.0000`** | `55.93` | **`98.00`** | `111.42` | — |

### 17.2 Four-Subject VCAA Assessment Generation ([bench_phase4_full_acceptance.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_phase4_full_acceptance.py))

- **Compositional & Independent Solver**: `20 / 20` (`1.00`) generated questions independently verified by `IndependentCandidateSolver`, `17` distinct `CanonicalMathIR` structures (`85%` structural diversity).
- **Assembled Exam Booklets (`0` cross-subject leaks, `1.0` det + independent solver pass rate, `0` external API calls, `real_teacher_approved = False`)**:
  - `MM_Exam1_40m_TechFree` (`40` marks, `9` Qs, `9` distinct IR, `4,449 B` LaTeX / `5,369 B` HTML)
  - `MM_Exam2_80m_CAS` (`80` marks, `26` Qs, `10` distinct IR, `9,998 B` LaTeX / `11,577 B` HTML)
  - `SM_Exam1_40m_TechFree` (`40` marks, `8` Qs, `7` distinct IR, `3,904 B` LaTeX / `4,754 B` HTML)
  - `GM_Exam1_40m_CAS` (`40` marks, `40` Qs, `15,336 B` LaTeX / `17,421 B` HTML)
  - `FM_Written_80m` (`80` marks, `24` Qs, `9,175 B` LaTeX / `10,621 B` HTML)
  - `MM_TopicSpecialist_Differentiation` (`10` marks, `3` Qs, `3` distinct IR, `1,794 B` LaTeX / `2,397 B` HTML)
- **Guarded A/B Framework Check**: `live_api_authorized = False` (`0` real paid API spend; mocked Arm A vs Arm B verified `3 / 3` independent solver passes).

---

## 18. Root-Cause Fixes, Remaining Objective Risks & Next-Phase Roadmap

### Key Engineering Fixes Uncovered During Verification
1. **SQLite `MATERIALIZED + CROSS JOIN` FTS5 Fix** ([storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py)): SQLite's planner originally drove `top_fts` from `idx_questions_tenant_subject` (`~40k` rows), causing `100k` BM25 queries to hit `952–1,153 ms`. Enforcing `WITH top_fts AS MATERIALIZED (...) ... CROSS JOIN questions q` reduced `100k` `P95` ~10x to `69.41–113.36 ms`.
2. **Order-Invariant AST Posting Scan & Zero-Overlap Penalty** ([engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/engine.py)): Removing the `[:2500]` slice on `ir:*`/`ast:*` postings eliminated insertion-order blindness on `100k` corpora, and penalizing zero-core-term AST-only hits fixed false positives.
3. **Polarity Regex Tightening** ([math_features.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/math_features.py)): Prevented modulus `|x|` and table column dividers `\begin{array}{|c|c|}` from mis-firing `cond_prob`, and prevented column vectors from mis-firing `transition_matrix`.
4. **SymPy Proposition & Relational Interval Guards** ([verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py), [latex_parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/latex_parser.py)): Handled SymPy `bool`/`BooleanAtom` results without calling `.free_symbols` and guarded `_try_parse_interval` against relationals (`=`, `<`, `>`).
5. **Attribution Keyword Coverage** ([attribution.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/attribution.py)): Mapped `"overline"` (`C00 overline_as_minus`) cleanly to Category `B_STRUCTURE_FORMAT_CONVERSION`.

### Remaining Objective Risks & Next-Phase Actions
1. **Upstream `source_fidelity` Verification Required for Real RAG**: Because `0 / 10,893` exported records have `source_fidelity.status == "verified"`, MIE rightly admits `0` bank items into `GENERATION_RAG`. Next step: integrate Claude's page/crop-level fidelity pipeline or teacher verification UI to populate cryptographic `source_fidelity` evidence on clean `dev` questions.
2. **Upstream OCR / Font Corruption (`2,135 / 5,600` in Categories A+B)**: Over 38% of parsed dev formulas fail due to upstream OCR/font glyph loss or broken delimiters, and `raw_source` is `"none"` across all records. Passing raw DOCX OMML / PDF glyph metrics in Contract v1.2 would unlock deeper diagnostics.
3. **Human Pedagogical Clinical Audit & Authorized Live API A/B Benchmark**: Once authorization is granted and VCE teachers review assembled booklets, execute the real blinded teacher clinical evaluation and authorized `Arm A` vs `Arm B` live Gemini API comparison.
