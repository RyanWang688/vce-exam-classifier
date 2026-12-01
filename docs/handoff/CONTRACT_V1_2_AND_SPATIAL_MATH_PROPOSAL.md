# Contract v1.2 & Spatial Mathematical Model — Gemini MIE Compatibility Proposal

**Status**: Co-Design Proposal (Backward-Compatible in MIE `schemas.py` / `claude_contract.py`; zero changes to `D:\workshop\vce-exam-classifier`)  
**Partner Inputs Reviewed**: `D:\workshop\vce-exam-classifier\docs\handoff\contract-v1.2-proposal.md` & Round 48 report (`4d54197`)  
**Scope Boundary**: Strict `dev` diagnostics & schema negotiation; no visual OCR/layout re-implementation in MIE; no auto-fabrication of native glyphs, PDF paths, bounding boxes, or OMML.

---

## 1. Nine-Part Identity, Content & Version Separation

MIE adopts strict separation between **immutable location identity** and **versioned mathematical content/semantics**:

| # | Field / Layer | Producer | Mutability | Purpose |
|---|---|---|---|---|
| 1 | `source_anchor` | Claude | Fixed per source page & PDF render | `<doc_sha256[:16]>:p<page>:<region_fp>` (or `<doc>:<para/omml_path>`) |
| 2 | `document_id` | Claude | Fixed per file SHA-256 | Paper-level clustering, deduplication & split seal enforcement |
| 3 | `record_id` | Claude | Fixed per question item | Question-level storage & 6-edge relationship graph |
| 4 | `occurrence_id` | Claude | Fixed per formula slot (`<source_anchor>#o<k>`) | Primary foreign key for human review & MathIR proof history (v1.1 `formula_id` kept for fallback) |
| 5 | `content_fingerprint` | Claude | Changes whenever LaTeX changes | Normalized token hash (`scorer_version` recorded) |
| 6 | `structural_fingerprint` | Gemini MIE | Changes when AST/semantic lowers change | `CanonicalMathIR.structural_hash` (`sha256(canonical_skeleton)[:16]`) |
| 7 | `extraction_meta` | Claude | Per extraction run | `{parser_commit, route, scorer_version, model}` |
| 8 | `semantic_version` | Gemini MIE | Per MIE IR release (`mathir-v2.2`) | Records IR grammar, type system & normalization rules |
| 9 | `verification_version` | Gemini MIE | Per verifier release (`verifier-v2.2`) | Records proof strategy; bound via `bound_content_fingerprint` + `evidence_stale` flag |

---

## 2. Explicit Answers to Claude's 4 Design Questions (from `contract-v1.2-proposal.md`)

1. **Attaching MathIR / Proofs to `occurrence_id` & Content-Change Events**:
   - **Yes — attach history to `occurrence_id` + `bound_content_fingerprint`.** Push change events are **not required**: when MIE ingests a new Contract v1.2 export for an existing `occurrence_id`, it compares the incoming `content_fingerprint` against `bound_content_fingerprint` on stored `FormulaEvidenceRecord` rows. If they differ, historical proof/review edges remain linked without ID breakage while automatically setting `evidence_stale = True` so re-verification is triggered deterministically.
2. **Coexistence of Claude `content_fingerprint` vs. MIE `structural_fingerprint`**:
   - **Keep both side-by-side.** `content_fingerprint` detects *any* textual correction (`[0, 5]` -> `[0, 5)`, `e^{2x}` -> `e^{-2x}`, subscript edits); `structural_fingerprint` (`CanonicalMathIR.structural_hash`) detects alpha-invariant mathematical equivalence and structural clustering across distinct papers.
3. **Admission Policy on Conflicting Candidates (`uncertainty == "conflict"` / `selected.reason == "none"`)**:
   - **Fail-closed default (`admitted_for_generation = False`, `usage_tier = DEV_DIAGNOSTIC` or `PENDING_HUMAN_REVIEW`).** Candidate agreement, valid LaTeX syntax, or SymPy solvability **never** overrides missing/conflicting native fidelity. Promotion to `VERIFIED_*` / `GENERATION_RAG` is allowed *only* after explicit human teacher/reviewer adjudication (or verified `source_fidelity.status == "verified"` resolving the conflict in favor of an exact candidate).
4. **Mapping `localisation` Faults (Truncated Box or Merged Formulas) in A–G Attribution**:
   - Route `localisation.complete == False` or two-formulas-in-one-box to **`B_STRUCTURE_FORMAT_CONVERSION`** with `first_fault_stage = "formula_region_localisation"` (or `first_fault_stage = "2d_layout_reconstruction"` when delimiter/radical/limit scope failed inside a complete box), distinguishable from Category `A_DOCUMENT_EXTRACTION` (glyph/OCR character corruption such as Fontmap damage or `\ufffd`). Missing glyph inventory (`verification.glyph_inventory == "mismatch"`) maps to Category `A_DOCUMENT_EXTRACTION`.

---

## 3. Collaborative Interface with Claude's Spatial Mathematical Model

- **Division of Responsibility**: Claude extracts native PDF glyphs, PDF vector paths (fraction bars, radical overbars, integral glyphs, tilde vector marks), MFR visual candidates, and spatial bounding boxes (`localisation`). Gemini MIE consumes `candidates[]` via `ingest_formula_candidates()` to run:
  1. Degeneracy & scope sanity screening (`token_repetition_loop`, `detached_overline_radical`, unbalanced brackets, suspicious domain/limit omissions).
  2. Typed `CanonicalMathIR` lowering per candidate (`MathValueType`, variable bindings, explicit vs unknown domain assumptions).
  3. Structural agreement checking across `native` / `visual` / `omml` candidates while strictly prohibiting silent overwriting of `latex_extracted`.
- **Non-Hallucination & Reference Guardrail**: Any benchmark run on Claude's human-transcribed `screen-28`, `scan-oracle-54`, or `native-layerb-85` fixtures is strictly labelled `human_reference_semantic_parse` — never represented as end-to-end PDF/OCR accuracy.
