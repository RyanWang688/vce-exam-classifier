# ADR-009: Evidence-Driven Admission Policy, Contract v1.1 Interoperability & A–G Error Attribution

- **Status**: Accepted & Implemented (Phase IV P0-B & P1-A Intervention)
- **Date**: 2026-12-01
- **Authors**: Antigravity (Gemini) — MIE Chief Software Architect & Quality Assurance Lead
- **Cross-Engine Schema**: `D:\workshop\vce-exam-classifier\contracts\question-record.v1.schema.json` (v1.0 & v1.1)

## 1. Context & Verified P0-B / P1-A Deficiencies

Cross-engine verification (Round 46) established two critical gaps in `mie.data.claude_contract`:

1. **Single-Scalar Confidence Conflation (`claude_contract.py:120-140`)**:
   - MIE previously promoted an upstream record to `QualityTier.AUTO_VERIFIED` whenever `extraction_confidence >= 0.85`, `has_damaged_latex == None`, marks matched, and `answers` was non-empty.
   - It did **not** consume `verification.source_fidelity`, `verification.latex_syntax_ok`, `verification.structure_valid`, `document.input_type`, or `dataset.set` at retrieval/RAG consumer boundaries.
   - Claude's audit showed `4 / 12` warning-free sample questions had severe silent extraction errors (`100%` of `10,893` current records have `source_fidelity.status == "not_verified"`). Claude temporarily capped `extraction_confidence <= 0.5` in `contract_compat.py`, which is a fragile point-in-time mitigation rather than a principled MIE architectural invariant.
2. **Archive & Validation Split Leakage Risk at Consumers**:
   - `SQLiteQuestionRepository.upsert_questions` indexed all stored rows—including `archive` SACE (`320`), examiner reports (`87`), empty VCE (`87`), and `rejected` items—into `questions_fts`.
   - Generation pipelines (`pipeline.py`, `assembler.py`) queried retrieval without enforcing `DatasetSplit.DEV` + `admitted_for_generation == True`.
3. **Lack of Unified Cross-Engine Error Attribution & Formula Evidence Chain**:
   - Without Contract v1.1 `formulas[]` consumption and `A–G` root-cause attribution, upstream OCR/font corruption (`A/B`) was easily conflated with MIE symbolic parser/verifier limits (`D/E`).

## 2. Decision & Architecture

1. **Decoupled 9-Dimensional `VerificationEvidenceBundle` (`mie.data.schemas`)**:
   - Explicitly separates: (1) `extraction_confidence`, (2) `warning_free`, (3) `latex_syntax_ok`, (4) `structure_valid`, (5) `source_fidelity{status, method, scope, evidence_ref}`, (6) `semantics_status`, (7) `answers_status`, (8) `teacher_review_status`, and (9) `uncertainty_flags` + `policy_version`.
2. **Versioned Fail-Closed `EvidenceDrivenAdmissionPolicy` (`mie.data.admission`, `admission-v1.0`)**:
   - Unknown/unsupported contract versions, missing `verification` on v1.1 exam records, forged high confidence (`0.99`), `kb_eligible=True`, or post-hoc appended `answers` **cannot** promote an `EXAM_PARSED` record above `QualityTier.RAW_PARSED` unless `source_fidelity.status == "verified"` (with positive `method` and `scope`), `latex_syntax_ok == True`, and MIE `semantics_status == "verified"`.
   - Enforces eight explicit `UsagePermissionTier` levels:
     `ARCHIVE_ONLY`, `DEV_DIAGNOSTIC`, `PENDING_HUMAN_REVIEW`, `PENDING_SEMANTIC_VERIFICATION`, `VERIFIED_MATH_CONTENT`, `VERIFIED_ANSWERS`, `HIGH_TRUST_GENERATION_REF`, `TEACHER_APPROVED_CURATED`.
   - `VAL` records are permanently restricted from `admitted_for_generation` (`HIGH_TRUST_GENERATION_REF`), regardless of evidence status. `ARCHIVE_ONLY` (`SACE`, examiner reports, empty text) has `retrievable = False` and is excluded from `questions_fts`.
   - Evidence revocation (`reevaluate_question_admission`) immediately clears `admitted_for_generation` / `retrievable` and purges stale entries from FTS5, retrieval caches, and AI Gateway prompt fingerprints (`policy_version`).
3. **Consumer-End Security Enforcement**:
   - `SQLiteQuestionRepository` enforces FTS5 admission (`retrievable=1 AND input_type='vce' AND split_set NOT IN SEALED AND quality_tier != 'rejected'`) and query-level facet filters.
   - `HybridMathRetrievalEngine` enforces `RetrievalUsageContext` (`CURATED_SEARCH`, `GENERATION_RAG`, `VAL_EVALUATION`, `DEV_DIAGNOSTIC`) and supports incremental `sync_question()` without stale cached hits.
   - `/v1/questions/search`, `AutonomousGenerationPipeline`, and `ExamAssemblyEngine` enforce strict usage contexts.
4. **Contract v1.0/v1.1 Formula Evidence Chain & Unified A–G Attribution (`mie.math_semantic.attribution`)**:
   - Consumes `formulas[]` into `FormulaEvidenceRecord` preserving provenance, split, pages, crop regions, `raw_source` (`"none"` never fabricated), `latex_extracted` vs `latex_normalized`, `CanonicalMathIR`, variables/domain/units, and conversion loss flags.
   - Attributes failures deterministically into Categories `A` (Doc Extraction), `B` (Structure/Format), `C` (Contract/Serialization), `D` (MIE Semantic Error), `E` (Verification Limitation), `F` (Source Document Defect), and `G` (Evaluation Error).

## 3. Risks & Rollback

- **Risk**: Synthetic or teacher-authored unit fixtures in legacy tests construct `CanonicalQuestion` directly without Contract v1.1 `verification`. **Mitigation**: `OriginType in (HUMAN_AUTHORED, SYNTHETIC, AI_GENERATED)` defaults remain isolated from `OriginType.EXAM_PARSED`, which unconditionally passes through `EvidenceDrivenAdmissionPolicy`.
- **Rollback**: Schema v3 columns (`usage_tier`, `retrievable`, `admitted_for_generation`, `input_type`, `source_fidelity_status`) have reversible `down_sql` migrations via `MigrationRunner`.
