# ADR-008: Question Identity, Six-Relationship Graph & Non-Destructive Ingestion Reconciliation

- **Status**: Accepted & Implemented (Phase IV P0-A Intervention)
- **Date**: 2026-12-01
- **Authors**: Antigravity (Gemini) — MIE Chief Software Architect & Data Engineering Lead
- **Supersedes / Upgrades**: Phase I–III destructive filtering in `mie.data.dedupe` & `mie.data.claude_contract`

## 1. Context & Verified Forensic Root Causes

Independent cross-engine experiments on `D:\workshop\vce-bank\contract-r45.jsonl` (`SHA256: 44052073a2c8ac66a078c069f92b0b79db71c7fb2d31bfa7adaa35859e3793bb`, Claude commit `586b33c`, `split-2026-12-01-v4.json`, `10,893` records = `9,350` `dev` + `1,543` `val`) revealed that `ingest_claude_bank_export` dropped `7,973 / 9,350` (`85.27%`) of `dev` questions without DB persistence. Forensic reproduction traced five compounding root causes:

1. **Degenerate `# # # #` Black-Hole Shingle + Unbounded Minimum-Containment (`dedupe.py:31-44, 103-107`)**:
   - `skeleton_shingles` stripped all LaTeX commands (`re.sub(r"\\[a-zA-Z]+", " ", text)`) and masked every digit and single-character token (`x, y, a, 1, 2`) to `#`.
   - Record `754ab485a4ba:Section A:20` (OCR-garbled fractions) collapsed to a **1-element set `{'# # # #'}`**.
   - `QuestionDeduplicator.check` verified `len(c_sk) >= 6` on the incoming candidate *only*, never on the indexed reference `self._skeletons[sid]`, and used asymmetric containment `inter / min(len(a), len(b)) = 1 / 1 = 1.0 >= 0.72`. Thus that single record absorbed **`7,638 / 9,350` (`81.69%`)** of `dev`.
2. **Exam Layout Boilerplate & Archive Contamination**:
   - Shared page footers (`"You may write on this page if you need more space..."`) inflated skeleton overlap between unrelated questions (e.g., SACE `2d28e68ab40f:-:10` `"A graph of y=f(x) is shown below:"` vs `2d28e68ab40f:-:6` `"Find all values of a for which \int_{-2}^a..."`, `skel=0.8158`).
   - `archive` records (`320` SACE, `87` examiner reports, `87` empty-text VCE items) were mixed into the active VCE dedupe pool.
3. **Unreadable Placeholders & Empty Strings**:
   - `6b289a3b81c1:Section A:1` (`"[EQUATION OR OBJECT: unreadable]"`) absorbed `85` unrelated items; empty-text archive items (`""`) collided on SHA-256 (`823cfd50c9a1:-:22`, `30` collisions); LaTeX-stripped shells collapsed distinct visual questions.
4. **Disabled AST Guard (`migration.py:252-280`)**:
   - `VceBankAdapter` left `q.math_expressions = []`, making `not c_ast` trivially `True` and bypassing `ast_jac >= 0.70`.
5. **Destructive Order-Dependent Hard-Skip & Quadratic Scan (`claude_contract.py:114-117`)**:
   - `if ded.check(q) is not None: continue` discarded records without SQLite persistence, provenance links, or reconciliation, varied with import order, and scaled `O(N^2)`.

## 2. Candidate Architectures Considered

1. **Option 1 — Threshold Tuning Only** (raise `skeleton_threshold` to `0.90`, `min_len` to `12`): Rejected. Leaves boilerplate collisions, empty-shell hashes, order sensitivity, and destructive record loss intact.
2. **Option 2 — MinHash LSH Deleting Duplicates**: Rejected. Deletion destroys publisher/year provenance and conflates mathematical similarity with duplicate identity.
3. **Option 3 (Chosen) — Six-Relationship Non-Destructive Identity Graph + Math-Aware Inverted Blocking + Transactional Reconciliation Ledger**: Separates identity, exact duplicates, near duplicates, structural similarity, template families, and generation originality cleanly; persists 100% of records in SQLite (`false_deletion_rate = 0%`).

## 3. Decision & Architecture

We cleanly separate six distinct mathematical data relationships (`mie.data.dedupe`):

1. **Record Identity (`RecordIdentity`)**: Stable `(source_id, paper_id, content_version_hash)` for idempotent upsert, versioning, and provenance tracking.
2. **Exact Duplicate (`EXACT_DUPLICATE`)**: Order-independent equivalence classes using whitespace-normalized full content + LaTeX tokens + structural math IR hashes, electing a deterministic canonical representative (`min(source_id)`). Explicitly refuses to merge empty stems, `[EQUATION OR OBJECT: unreadable]` placeholders, or figure-dependent visual stems across distinct papers.
3. **Near Duplicate (`NEAR_DUPLICATE`)**: Math-aware comparison stripping only non-mathematical exam boilerplate (`strip_exam_boilerplate_for_comparison`), retaining structural math tokens (`op_int`, `op_frac`, `op_sin`, `op_log`, `op_vec`, `op_mat`, etc.), filtering `#num/#var`-only degenerate shingles, requiring symmetric length bounds (`min_len / max_len >= 0.60`, `len >= 8` on both sides) + `CanonicalMathIR` operator compatibility + compatible solving-target verbs (never merging differentiation with anti-differentiation/domain/integration). Uses inverted shingle posting lists (`O(k)` per item). Linked reversibly as `confirmed` or `candidate`, never deleted.
4. **Mathematical Structural Similarity (`STRUCTURAL_SIMILARITY`)**: Links questions sharing `CanonicalMathIR.structural_hash` or `VCEKnowledgeGraph` strategy regardless of distinct problem context.
5. **Template Family (`TEMPLATE_FAMILY`)**: Groups parameter variants (e.g., `\cos(-2x+3)` vs `\cos(5x-1)`) under a deterministic `template_family_id` while preserving each question's independent educational identity.
6. **Originality Assessment (`OriginalityAssessment`)**: Used downstream at generation/assembly time to check structural novelty against reference items; never deletes repository records.

Every ingestion batch writes an `IngestionReconciliationLedger` (`mie.data.reconciliation`, SQLite table `ingestion_ledger`) tracking all 11 non-mutually-exclusive state dimensions (`received`, `accepted`, `stored`, `exact_duplicate`, `linked_near_duplicate`, `quarantined`, `rejected`, `failed`, `indexed`, `retrievable`, `admitted_for_generation`) verified against independent SQLite table counts.

## 4. Expected Impact, Risks & Rollback

- **Integrity**: Preserves `10,893 / 10,893` (`100.0%`) exported dev+val records in SQLite with intact provenance and full relationship auditability; `0%` false deletion.
- **Performance**: Inverted shingle indexing eliminates the `O(N^2)` ~92s bottleneck on 9,350 records down to linear blocking time.
- **Maintenance & Rollback**: Schema v3 in `mie.data.storage` is strictly additive with `down_sql` rollback to v2 via `MigrationRunner.rollback_to(2)`. Existing `QuestionDeduplicator` callers (`pipeline.py`, `assembler.py`, `quality.py`) continue working seamlessly with degenerate black-hole bugs removed.
