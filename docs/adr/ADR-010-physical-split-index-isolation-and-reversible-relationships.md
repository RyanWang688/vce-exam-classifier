# ADR-010: Physical Split-Partitioned Index Isolation & Reversible Non-Destructive Relationships

- **Status**: Accepted & Implemented (Phase IV-B P0-A / P0-B Closure)
- **Date**: 2026-12-02
- **Authors**: Antigravity (Gemini) — MIE Chief Software Architect & Reality Checker

## 1. Context & Verified Findings from `ab29755` Audit

Independent database forensics on `contract-r45.jsonl` (`10,893` records = `9,350 dev` + `1,543 val`) proved two structural risks:

1. **Logical-Only Query Filtering Still Leaked `1,484` `val` Records into `dev` Index Statistics**:
   - In Schema v3 (`storage.py`), `questions_fts` indexed `10,396` non-archive VCE rows (`8,912 dev` + `1,484 val`).
   - Although `HybridMathRetrievalEngine.search` filtered results on `split_set`, `val` documents still participated in FTS5 global `N`/`df`/`IDF`/`avgdl` BM25 weights, `LocalSVDEmbeddingProvider.fit_corpus(docs)` (`vocab`/`idf`/`proj`), and `_ast_inv` posting lengths.
   - Furthermore, `CURATED_SEARCH` allowed `DEV_DIAGNOSTIC` (`2,358` flagged/damaged `dev` records) alongside `6,554` `PENDING_HUMAN_REVIEW` records.
2. **Remaining 7 Edge Errors in 132-Pair Hard Deduplication Benchmark**:
   - Denominator audit: `4 / 108 = 3.70%` false-merge rate across true negative pairs (`4 / 132 = 3.03%` across all pairs), `0.00%` false deletion.
   - Root causes: `word_shingles` retained presentation wrappers (`\displaystyle`, `\left`, `\right`); inequality/interval directionality (`x > 0` vs `x < 0`) was collapsed; short distinct sub-parts (`#pa` vs `#pb`) were drowned out by long shared stems; and visual-stem candidate matching (`vis_pair`) ignored differing numeric constants (`not same_nums`).
   - `EXACT_DUPLICATE` clustering also needed split-bounded representatives so a `val` record could never become the canonical representative of a `dev` record.

## 2. Decision

1. **Physical Split-Partitioned FTS5 Tables (`SchemaMigration` v4)**:
   - Partition SQLite full-text tables physically:
     - `questions_fts`: strictly `dev` and `production` VCE non-archive items (`8,912` rows on `contract-r45.jsonl`, `0` `val` rows).
     - `questions_fts_val`: strictly `val` VCE non-archive items (`1,484` rows).
     - `questions_fts_bench`: strictly `synthetic_benchmark` items used in `25k`/`100k` synthetic stress tests.
   - `SQLiteQuestionRepository.fts_search` / `fts_search_ids` query **only** the virtual FTS table(s) corresponding to `allowed_splits` (default `(DEV, PRODUCTION)`).
   - `HybridMathRetrievalEngine.rebuild_index(allowed_splits=(DEV, PRODUCTION))` fits TF-IDF+SVD, BM25, AST postings, and KG strategies strictly over `allowed_splits`, guaranteeing **zero statistical differential (`delta == 0.0`)** when `val` records are added, modified, or removed.
2. **`CURATED_SEARCH` vs `DEV_DIAGNOSTIC` Consumer Gate**:
   - `CURATED_SEARCH` now excludes `DEV_DIAGNOSTIC` (`usage_tier` check) unless `include_dev_diagnostic=True` is explicitly passed; damaged/flagged records remain inspectable under `DEV_DIAGNOSTIC`.
3. **Algorithm `identity-graph-v2.1` & Reversible Relationships**:
   - Strip formatting wrappers inside `word_shingles`, enforce directional constraint & domain signatures (`extract_constraint_signature`), require sub-part numerical/text compatibility (`parts_compatible_for_duplicate`), gate visual-stem candidates on `same_nums`, bound `EXACT_DUPLICATE` representatives within `split_set`, and expose `revoke_relationship_edge` / `restore_relationship_edge` on SQLite `question_relationships` (`revoked`, `revoked_reason`) with zero record deletion.

## 3. Consequences

- Adding, editing, or deleting `val` records leaves `dev` FTS5 BM25 scores, SVD subspaces, candidate pools, top-k rankings, and generation RAG completely bit-identical.
- `contract_compat.py` remains `5 / 5 PASS`; `admitted_for_generation` remains `0 / 10,893` until upstream `source_fidelity.status == "verified"`.
