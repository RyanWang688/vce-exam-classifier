# ADR-011: Typed CanonicalMathIR v2, Epistemic Error Attribution & Multi-Candidate OCR Ingestion

- **Status**: Accepted & Implemented (Phase IV-B P1-A / P1-B / P1-C / P1-D)
- **Date**: 2026-12-02
- **Authors**: Antigravity (Gemini) — MIE Chief AI Engineer & Software Architect

## 1. Context

Phase IV established baseline Split v4 `dev` parsing at `3,196 / 5,600` (`57.07%`), alongside an attribution total of `3,035` (`A=1,091, B=1,042, D=847, G=55`) over `2,404` unparsed formulas. Deep forensics revealed four systemic flaws:

1. **Question-Level Flag Bleed (`+631` Spurious Attributions)**: Checking `"formula-unparsed"` on parent question quality flags mis-attributed `631` *successfully parsed* formulas to Category `B`.
2. **Missing Epistemic Certainty States**: Attribution conflated heuristic/ungrounded `ocr-text` warnings (`raw_source="none"`, no glyph/page proof) with confirmed document extraction defects.
3. **Systematic VCE LaTeX & Sandbox Gaps in `2,404` Failures**:
   - `FORBIDDEN_CODE_KEYWORDS` regex `\b...\b` falsely matched mathematical `\lambda` / `\Lambda` (`66+` blocks) without blocking actual Python `lambda`.
   - `diagnostics.py` flagged valid half-open intervals `t \in [0, 5)` (`320` items) as `unbalanced_parentheses`.
   - `latex_parser.py` lacked systematic handling for VCE vectors (`\underset{\sim}{\mathrm{i}}`, `184` items), spaced `\log _{e}(...)`, bracketed Leibniz derivatives `\frac{d}{dx}[...]`, `\overline{z}` complex conjugates, symbolic degrees `\theta^{\circ}`, `f(x) = \begin{cases} ... \end{cases}` piecewise rules, trailing domain/set constraints (`z \in \mathbb{C}`, `z_2 \ne 0`), discrete `array` probability tables, and hypothesis pairs (`H_0`, `H_1`).
4. **Upstream Hybrid Math-OCR Candidate Preparation**: Claude's Phase IV-B architecture (`docs/eval/mathocr-candidates.md`) combines native PDF glyph runs with targeted Pix2Text MFR 1.5 OCR (`24/28` clean, `49/54` oracle scan crops), requiring MIE to store competing candidates without silently substituting unverified math.

## 2. Decision

1. **Break `mie.math_semantic` <-> `mie.data` Circular Import**: Lazy-import `codecs` inside `attribution.py:build_formula_evidence_record` so either package imports cleanly in any order.
2. **12-Stage `FormulaEvaluationLedgerRow` & Cluster-Aware Reporting**:
   - Explicitly record all 12 independent gates per formula (raw existence, completeness, Claude string, source evidence, syntax validity, AST, IR, domain retention, semantic status, symbolic proof, abstention).
   - Report real formula evaluation with raw counts (`N=5,600`), structural-hash deduplicated counts, and paper-clustered bootstrap 95% confidence intervals.
3. **Closed-Loop A–G Attribution with `AttributionCertainty`**:
   - Separate per-formula flags from question context flags so valid formulas are not blamed for sibling failures.
   - Classify fault certainty into `confirmed_extraction_error`, `suspected_extraction_error`, `confirmed_semantic_error`, `suspected_semantic_error`, `insufficient_evidence`, and `unknown` based on concrete raw glyph/page/OMML/human-review evidence.
4. **Unified Typed `CanonicalMathIR` v2 & Multi-Candidate `FormulaEvidenceRecord`**:
   - Preserve domain constraints, set algebra (`SetIn`, `Interval`, `Union`, `Complement`, `NumberDomain`), `Conjugate`, VCE unit vectors (`vec_i`, `vec_j`, `vec_k`), piecewise compound predicates, probability tables, and continuation fragments across Content MathML round-trips (`<condition>`, `<conjugate/>`, `<in/>`, `<reals/>`, `<complexes/>`).
   - Extend `FormulaEvidenceRecord` with `candidates: list[FormulaCandidateEvidence]`, `candidate_conflict`, `selection_rationale`, and MFR degeneracy detection (`token_repetition_loop`, `detached_overline_radical`, `isolated_pi_superscript`), strictly prohibiting silent replacement of `latex_extracted` or permission tier promotion without verified `source_fidelity`.

## 3. Consequences

- Clean `dev` formula understanding rises substantially via general grammar/IR upgrades without per-item hardcoding or weakening `14 / 14` sandbox security checks.
- Attribution sums satisfy exact conservation (`total == clean_no_fault + attributed_A..G`) with full confusion-matrix traceability against `formula-review-2026-12-02.json`.
