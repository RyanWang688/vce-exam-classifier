# Phase IV-B — Trustworthiness Closure, Authentic Mathematical Semantics & Retrieval Intelligence Report

**Repository**: `D:\workshop\vce-math-intelligence` (`feature/mathematical-intelligence-engine`)  
**Upstream Baseline**: `ab29755` (read-only partner repository `D:\workshop\vce-exam-classifier` @ `3438f1b`, completely unmodified)  
**Canonical Data Corpus**: `D:\workshop\vce-bank\contract-r45.jsonl` (`SHA256: 44052073a2c8ac66a078c069f92b0b79db71c7fb2d31bfa7adaa35859e3793bb`, parser commit `586b33c`, `split-2026-12-01-v4.json`, `10,893` records = `9,350 dev` + `1,543 val`)  
**Architecture Decision Records**: [ADR-010](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-010-physical-split-index-isolation-and-reversible-relationships.md), [ADR-011](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-011-typed-mathir-v2-epistemic-attribution-and-multi-candidate-ocr.md)

---

## Executive Verdict & Production Boundary

Phase IV-B closes the primary trustworthiness, epistemic attribution, physical split isolation, and evaluation-credibility gaps identified on commit `ab29755`, without inflating metrics or mixing synthetic and held-out splits:

- **Physical Split Isolation (`zero_differential_verified == True`)**: `SchemaMigration` v4 partitions SQLite FTS5 physically into `questions_fts` (`dev`/`production`), `questions_fts_val` (`val`), and `questions_fts_bench` (`synthetic_benchmark`), while fixing deterministic SVD initialization (`svds(..., random_state=42)`). Adding `500` `VAL` rows or mutating `500` `VAL` rows yields **`0.0` delta** across BM25 scores, SVD IDF vectors, vocabulary, AST postings, and top-10 `DEV` search rankings.
- **Data Integrity & Non-Destructive Identity (`identity-graph-v2.1`)**: `10,893 / 10,893` canonical records persist with `0` provenance loss and idempotent re-ingest (`10,893`). On both the frozen `132`-pair hard dedupe suite (`128 / 132 = 96.97%`) and an independent `97`-pair disjoint `dev`-paper suite (`94 / 97 = 96.91%`), **false-merge rate is `0.0%`** and **false-deletion rate is `0.0%`**.
- **Formula Semantics & Closed-Loop Attribution**: On `5,600` unique `dev` VCE formulas (`75` papers), `CanonicalMathIR` v2 parses **`3,537` (`63.16%`)**, up from `57.07%` (`+6.09 pp`), with **`100.0%`** Content MathML structural round-trip and **`0` false-positive bad proofs**. Exact conservation **`3,537 + 2,063 == 5,600`** holds after eliminating the `+631` sibling-flag bleed. On Claude's `82` human-verified ground-truth `dev` formulas, parse success reaches **`76 / 82` (`92.68%`)** (`23 / 28 = 82.14%` screen, `53 / 54 = 98.15%` scan oracle).
- **Authentic Production Acceptance Status**: **Not prematurely marked production-accepted.** `admitted_for_generation == 0` across all `10,893` exported records (`source_fidelity.status == "not_verified"`), `real_teacher_approved == False`, and `live_api_used == False` across all assembled VCAA exam manifests.

---

## P0-A — Closed-Loop Data Integrity, Denominator Reconciliation & `identity-graph-v2.1`

### 1. Root-Cause Classification of the 7 `ab29755` Errors (`132`-Pair Hard Dedupe Suite)

| # | Historical Failure on `ab29755` | Root Cause | `identity-graph-v2.1` Fix in [dedupe.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/dedupe.py) |
|---|---|---|---|
| 1–3 | `3` formatting variants (`e4a9424d610b:-:1/5/9`) fell back to `template_family` | LaTeX display macros (`\quad`, `\displaystyle`, spacing/font wrappers) altered shingle/similarity thresholds | Added `_PRESENTATION_MACRO_RE` stripping in `word_shingles` + formatting-variant skeleton match |
| 4 | `1` parameter variant (`091fd2c2848e:-:6`) fell to `near_duplicate` candidate | Visual reference equality (`vis_pair=True`) with differing numeric literals (`nums_eq=False`) lacked candidate promotion rule | Refined visual + numeric literal mismatch boundary (`vis_pair and same_nums` vs template parameter delta) |
| 5–6 | `2` domain flips (`754ab485a4ba:Section A:18`, `6b289a3b81c1:Section A:20`) false-merged | Domain bounds and directional inequalities were not bound to identity signatures | Added directional `extract_constraint_signature` + hash binding & constraint conflict guard |
| 7 | `1` sub-part mismatch (`e4a9424d610b:Section B:4#pa` vs `#pb`) false-merged | Incompatible `parts` count/label structures merged under stem similarity | Enforced `parts_compatible_for_duplicate` check before duplicate link emission |

### 2. Evaluation Results (`108` Negative-Pair Denominator Explicitly Separated)

| Evaluation Suite ([p0a.json](file:///D:/workshop/vce-math-intelligence/tmp-bench/phase4b_checkpoints/p0a.json)) | Pairs (`Neg Denom`) | Accuracy (`95% Wilson CI`) | Exact P / R | Near P / R | False Merges | Negative-Pair FPR (`95% CI`) | False Deletion |
|---|---|---|---|---|---|---|---|
| **Frozen `132`-Pair Suite (`v2.1`)** | `132` (`108` neg) | **`128 / 132 = 96.97%`** (`[0.9247, 0.9882]`) | `1.0000 / 1.0000` | `1.0000 / 0.6667` | **`0`** | **`0.00%`** (`[0.00%, 3.43%]`) | **`0.00%`** |
| **Disjoint `dev` Papers Suite (`97` pairs)** | `97` (`73` neg) | **`94 / 97 = 96.91%`** (`[0.9130, 0.9894]`) | `—` (`0` exact pairs) | `1.0000 / 0.8750` | **`0`** | **`0.00%`** (`[0.00%, 5.00%]`) | **`0.00%`** |

- All `4` remaining non-exact misses in `frozen_132_pair_eval_v2_1` occur in `2_formatting_variant` (`8 / 12` `ok`, `0` false merges); all `3` misses in `disjoint_dev_papers_eval` occur in `disjoint_fmt_variant` (`21 / 24` `ok`, `0` false merges). Zero negative pairs across categories `3`–`11` or `disjoint_diff_problems`/`disjoint_domain_flip`/`disjoint_subparts` were false-merged.
- **Reversible Relationship Revocation**: Verified via `revoke_relationship_edge`, `restore_relationship_edge`, and `get_relationships(..., active_only=...)` in [storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py) (`reversible_edge_revocation_verified == True`).
- **Cross-Split Homology Rule**: `EXACT_DUPLICATE` links never cross `dev`/`val`; cross-split identity homology emits `STRUCTURAL_SIMILARITY` (`cross_split_homology_audit`) only.

---

## P0-B — Physical Split Isolation, Denominator Audits & Consumer Gates

### 1. Exact Corpus Denominator Reconciliations ([p0b.json](file:///D:/workshop/vce-math-intelligence/tmp-bench/phase4b_checkpoints/p0b.json))

1. **`494` (Claude) vs. `497` (MIE) `archive_only` Reconciliation**:
   - Upstream `494`: `320` `unsupported:sace` + `87` `non_exam:report` + `28` `dev` empty VCE + `59` `val` empty VCE.
   - MIE adds **exactly `3` records** (`62e46efac465:-:4`, `97b6c5704e1f:-:4`, `fe7aa2c71629:-:4`) because `content.text == ""` AND all sub-part texts are empty despite upstream `parts=[]` being non-empty in tier `"extracted"` (`flags=['parts-sum-mismatch']`).
2. **`8,943` -> `8,912` -> `8,603` `dev` VCE Funnel**:
   - `8,943` raw `dev` VCE records in `contract-r45.jsonl` -> **`-31`** empty `archive_only` rows (`28` upstream empty + `3` empty sub-parts) -> **`8,912` non-archive `dev` FTS rows** (`2,358 dev_diagnostic` + `6,554 pending_human_review`) -> **`-309`** rows filtered by `is_substantive_for_identity` (`289` unreadable/OCR markers, `7` `< 18` chars, `13` insufficient alpha words) -> **`8,603` substantive clean `dev` VCE**.
3. **Physical FTS5 Table Distribution & Zero RAG Leakage**:
   - `questions_fts` (`dev`/`production`): **`8,912`** rows (`2,358 dev_diagnostic` + `6,554 pending_human_review`).
   - `questions_fts_val` (`val`): **`1,484`** rows (`420 dev_diagnostic` + `1,064 pending_human_review`).
   - `val_rows_inside_dev_fts`: **`0`**. `rag_admitted_count`: **`0`** across all `10,893` ingested rows until upstream `verification.source_fidelity.status == "verified"`.

### 2. Differential Zero-Delta Proof & Cross-Engine Compatibility

- **Differential `DEV` vs `DEV + 500 VAL` vs `DEV + 500 Mutated VAL` Test**:
  - `bm25_max_abs_delta_ab = 0.0`, `bm25_max_abs_delta_ac = 0.0`
  - `svd_idf_max_abs_delta_ab = 0.0`, `svd_idf_max_abs_delta_ac = 0.0`
  - `dev_indexed_count_abc = [60, 60, 60]`, `val_evaluation_hits_isolated_abc = [0, 10, 0]`, **`zero_differential_verified = True`**
- **Consumer Context Gate**: `CURATED_SEARCH` returns `20` hits with `curated_contains_dev_diagnostic == False` (excluding `DEV_DIAGNOSTIC` by default); explicit `DEV_DIAGNOSTIC` context returns `20` hits with `dev_diagnostic_contains_diag == True`.
- **Cross-Engine Compatibility (`contract_compat.py`)**: Exit `0` across all 5 contract checks (`10,893 / 10,893` ingested, `DatasetLeakageError` on sealed splits, `0` unadmitted admissions, `0` provenance/conservation loss).

---

## P1-A / P1-B / P1-C / P1-D — Authentic MathIR v2 Semantics, Epistemic Attribution & OCR Candidates

### 1. 12-Stage Ledger & Historical Metric Audit

`FormulaEvaluationLedgerRow` ([ir.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/ir.py), [attribution.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/attribution.py)) enforces uniform 12-stage accounting (`raw_input_present`, `input_structurally_complete`, `latex_syntax_valid`, `math_structure_complete`, `math_ast_built`, `math_ir_built`, `domain_and_assumptions_preserved`, `content_mathml_roundtrip_ok`, `symbolic_equiv_checked`, `symbolic_equiv_proved`, `abstention_required`, `error_category`). This confirms the earlier Phase III `68 / 150` and Phase IV `118 / 150` counts are **non-comparable** across Split v2 vs Split v4 and different parsing guards, and are superseded by Split v4 `5,600`-formula evaluation below.

### 2. `5,600` Unique `dev` VCE Formulas & `82` Claude Human-Verified Ground-Truth Formulas ([p1.json](file:///D:/workshop/vce-math-intelligence/tmp-bench/phase4b_checkpoints/p1.json))

| Metric / Cohort | Observed Result | Statistical Uncertainty / Notes |
|---|---|---|
| **`5,600` Unique `dev` VCE Formulas** | **`3,537 / 5,600` (`63.16%`)** parsed (`+6.09 pp` vs Phase IV `57.07%`) | Raw 95% Wilson CI **`[61.89%, 64.41%]`**; `75`-paper cluster bootstrap 95% CI **`[55.15%, 71.73%]`** |
| **Distinct Structural Hashes (`AST`)** | **`2,342`** unique parsed structural hashes | Prevents numerator inflation by repeated templates |
| **Domain / Assumption Preservation** | `domain_and_assumptions_preserved`: **`221 / 816`** domain-bearing formulas | `3,304` total IRs retain clean ledger assumption field; `content_mathml_roundtrip_on_parsed = 1.0000` |
| **Self-Equivalence Soundness** | **`686 / 1,200`** proved, `514` unverifiable, **`0` false positives** | Strict interval/domain & uninterpreted-function abstention |
| **Claude Human GT: `mathocr-screen-28`** | **`23 / 28` (`82.14%`)** parsed, `23 / 23` round-trip | 95% Wilson CI `[64.41%, 92.12%]`; `5` failures are `int1_A..E` with undefined `f(x), g(x)` inside integrals |
| **Claude Human GT: `mathocr-scan-oracle-54`** | **`53 / 54` (`98.15%`)** parsed, `53 / 53` round-trip | 95% Wilson CI `[90.23%, 99.67%]`; single miss `mav94q17_E` (`\frac{26}{5}+10\log_{e}5`, unspaced `\log_{e}5`) |

- **Complex Conjugate & VCE Syntax Preservation**: Setting `eff_real = False` when `\overline` or `\mathbb{C}` is present in [parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/parser.py) stops SymPy `real=True` from collapsing `conjugate(z) -> z` (tested via `\overline{z}` vs `z` distinct `structural_hash`). Also adds support for `\lambda` (while blocking Python `lambda`), `\underset{\sim}` vectors, `\frac{d}{dx}[...]`, `^{\circ}`, piecewise `or` conditions, trailing `, z \in \mathbb{C}` domain constraints, hypothesis pairs, and probability tables.

### 3. Diagnostic Breakdown & Closed-Loop A–G Attribution (`5,600 == 3,537 + 2,063`)

- **Parser Diagnostics on `5,600`**: `valid_parsed: 3,537`; unparsed (`2,063`): `malformed_latex_syntax: 1,202`, `semantic_lowering_error: 533`, `sandbox_safety_block: 248`, `ocr_or_font_encoding_corruption: 48`, `source_extraction_non_math_artifact: 30`, `unsupported_math_syntax: 2`.
- **Closed-Loop Attribution Conservation**: `clean_no_fault (3,537) + attributed_total (2,063) == 5,600` (**`conservation_exact: true`**), eliminating the prior `+631` sibling-flag bleed (`question_flags` separated from `formula_flags`):
  - **Categories**: `A_document_extraction_error: 1,083`, `B_structure_format_conversion_error: 619`, `D_math_semantic_error: 344`, `G_evaluation_error: 17`.
  - **`AttributionCertainty` Distribution**: `suspected_extraction_error: 1,715`, `suspected_semantic_error: 288`, `confirmed_semantic_error: 56`, `confirmed_extraction_error: 4`.
- **61-Item Human Review Confusion Matrix (`formula-review-2026-12-02.json`)**: `38 / 38` `A_document_extraction_error`, `16 / 16` `B_structure_format_conversion_error`, `7 / 7` `CLEAN_NO_FAULT` (**`61 / 61`** exact agreement).
- **Multi-Candidate OCR Non-Substitution (`FormulaCandidateEvidence`)**: Preserves competing `glyph_runs`, `pix2text_mfr`, and `omml` candidates without overwriting `latex_extracted` (`latex_extracted_preserved: true`), flagging `token_repetition_loop`, `detached_overline_radical`, `isolated_pi_superscript`, and `candidate_structural_conflict`.

---

## P2-A & P2-B — Retrieval Credibility Audit, Stratified `dev` Ablation & VCAA Exam Manifests

### 1. Credibility Audit of Phase IV `25k` / `100k` Scale Retrieval Numbers

In Phase IV (`PHASE4_DATA_INTEGRITY_ADMISSION_AND_SEMANTIC_REPORT.md`), scaling benchmarks appended synthetic distractors/queries onto `8,603` real `dev` records (`8,603 / 25,000 = 34.41%` real ratio; `8,603 / 100,000 = 8.60%` real ratio). On `100k`, `Phase4-Adaptive-MathIR+MMR` reported `MRR = 1.0000` alongside `Recall@10 = 0.9400` because rank-1 matched a synthetic target on every query (`MRR = 1 / 1 = 1.0`) while `Recall@10` divided retrieved matches by `min(10, |R|)` (`9.4 / 10` average across multi-relevant sets). Those numbers measure synthetic-confounder scaling & SQLite FTS5 latency (`P95 98.00 ms` after `MATERIALIZED + CROSS JOIN`), **not** unassisted `100k` authentic exam retrieval accuracy.

### 2. Clean Subject-Stratified Held-Out `dev` Retrieval Ablation ([p2.json](file:///D:/workshop/vce-math-intelligence/tmp-bench/phase4b_checkpoints/p2.json))

- **Setup**: Clean `dev` VCE (`8,603` items) split deterministically by paper ID per subject (`last 35%` -> **`171` held-out `dev` papers**, **`3,037` indexed questions**), **`64` non-circular natural/symbolic queries** across `8` concept/operator families (`0%` synthetic, `0%` `VAL` leakage).
- **Note on Held-Out Evaluation Design**: Indexing only `heldout_vce` (`3,037`) avoids mislabeling relevant matches in the excluded 65% papers as false negatives.

| Mode (`lambda=0.80` for `+MMR`) | Recall@10 | nDCG@10 | MRR | Paper Div@10 | Content Div@10 | P50 (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|
| `BM25` | `0.4359` | `0.4065` | `0.4887` | `0.8688` | `1.0000` | `4.45` | `7.56` |
| `MathIR-Only` | `0.4156` | `0.3926` | `0.5001` | `0.7844` | `0.9219` | **`2.05`** | `3.85` |
| `Dense-SVD` | **`0.5359`** | **`0.4977`** | `0.5598` | `0.8734` | `1.0000` | `2.13` | **`2.28`** |
| `BM25+MathIR` | `0.4818` | `0.4336` | `0.5508` | `0.8828` | `1.0000` | `5.09` | `6.99` |
| `Static-Hybrid-MMR` | `0.4760` | `0.4659` | **`0.6185`** | `0.8766` | `1.0000` | `5.32` | `8.05` |
| `Adaptive-MathIR-NoMMR` | `0.5120` | `0.4584` | `0.5475` | **`0.8922`** | `1.0000` | `5.68` | `8.22` |
| `Adaptive-MathIR+MMR` | `0.5135` | `0.4591` | `0.5475` | `0.8906` | `1.0000` | `8.27` | `13.46` |

- **Honest Reading**: On authentic OCR-noisy VCE stems (`0%` synthetic), `Adaptive-MathIR+MMR` outperforms `BM25` (`+7.76 pp` R@10), `MathIR-Only` (`+9.79 pp`), and `Static-Hybrid-MMR` (`+3.75 pp`) while delivering near-top paper diversity (`0.8906`), and `+MMR` causes **zero ranking degradation** vs `NoMMR` (`0.5135` vs `0.5120`). However, **`Dense-SVD` (`0.5359` R@10, `0.4977` nDCG@10) leads on unparsed/noisy VCE prose**, and **`Static-Hybrid-MMR` leads on `MRR` (`0.6185`)**, showing that AST/polarity routing still drops recall when real stems suffer LaTeX fragmentation.

### 3. Four-Subject VCAA `ExamProvenanceManifest` & Proactive Cross-Leak Audit

During exam assembly in [assembler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/exam_assembler/assembler.py), candidate selection now runs `detect_cross_question_leakage([*assembled_qs, cand])` proactively before slot commitment, eliminating verbatim answer leakage (e.g., `\frac{4}{5}` appearing in a later prompt).

| Blueprint (`6 / 6` Verified) | Questions (`Comp` / `Param`) | Unadmitted RAG | Independent Solver Verified | Structural Diversity Ratio | Conformity / Honest Disclosure | `real_teacher_approved` / `live_api_used` |
|---|---|---|---|---|---|---|
| `MM_Exam1_40m` | `9` (`9 / 0`) | `0` | `9 / 9` | **`1.0000`** | `marks_match_target:True`, `60 min` | `False` / `False` |
| `MM_Exam2_80m` | `26` (`26 / 0`) | `0` | `26 / 26` | `0.4231` | `structural_template_repetition:15/26` | `False` / `False` |
| `SM_Exam1_40m` | `8` (`8 / 0`) | `0` | `8 / 8` | `0.6250` | `structural_template_repetition:3/8` | `False` / `False` |
| `GM_Exam1_40m` | `40` (`38 / 2`) | `0` | `40 / 40` | `0.0500` | `structural_template_repetition:38/40` | `False` / `False` |
| `FM_Written_80m` | `24` (`23 / 1`) | `0` | `24 / 24` | `0.0833` | `structural_template_repetition:22/24` | `False` / `False` |
| `MM_TopicSpec` | `3` (`3 / 0`) | `0` | `3 / 3` | **`1.0000`** | `marks_match_target:True`, `15 min` | `False` / `False` |

---

## Verification & Quality Gates (Final Untouched Code)

| Gate | Command / Scope | Result |
|---|---|---|
| **Independent Symbolic Engine Benchmark** | [bench_math_2000.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_math_2000.py) | **`2,100 / 2,100`** verified (`1.0000` accuracy, `0` FP/FN); **`14 / 14`** adversarial blocked; `P50=6.3 ms`, `P95=27.52 ms`, `P99=64.13 ms`, `1` forced timeout recovered |
| **Lint & Formatting** | `ruff check src tests benchmarks` | **`All checks passed!`** (`0` errors) |
| **Unit & Integration Test Suite + Coverage** | `pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing` | **`53 passed` (`0` failed, `0` skipped)** in `130.45 s`; **`95.05%` total coverage** (`8,115` statements, `402` missed) |
| **Phase IV-B Checkpointed Audit Suite** | [bench_phase4b_trustworthiness.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_phase4b_trustworthiness.py) | All 4 stages (`p0a`, `p0b`, `p1`, `p2`) exited `0` with serialized checkpoints |

---

## Remaining Gaps Before True Production Acceptance

1. **Upstream `source_fidelity` & Glyph Provenance**: `0 / 10,893` exported rows carry `source_fidelity.status == "verified"` and `raw_source == "none"` across the batch export; integrating Claude's crop/page verification + multi-candidate JSON fields unlocks non-zero curated `GENERATION_RAG`.
2. **Real Pedagogical Breadth for `General Mathematics` & `Foundation Mathematics`**: While `IndependentCandidateSolver` verifies `100%` of assembled items, `GM_Exam1_40m` (`0.05`) and `FM_Written_80m` (`0.0833`) exhibit high structural template repetition and await expanded compositional generators plus blinded human VCE teacher sign-off.
3. **Authorized Live API Comparison**: Live Gemini/Claude/GPT A/B comparisons remain intentionally disabled (`live_api_used=False`) pending explicit API spend authorization.
