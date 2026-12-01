# ADR-006: Unified Canonical Mathematical Semantic Intermediate Representation (`CanonicalMathIR`)

## Status
Accepted (Phase IV — Mathematical Semantic Intelligence)

## Context
Phase III's independent audit on 150 real `Dev+Val` expressions exposed two fundamental limitations:
1. Only `68 / 150` expressions parsed and proved self-equivalent; the remaining `82` failures collapsed silently into `UNVERIFIABLE` (80) or `UnsafeMathInputError` (2) without distinguishing PDF OCR font corruption (`\x80`, `\ufffd`), non-math extraction fragments (`(a),(b)`), malformed LaTeX, chained comparisons (`-5 <= x <= 5`), or missing VCE grammar (`\ln x`, `\ne`, `\frac{dE}{dt}`, `f'(x)`).
2. Relying solely on raw LaTeX strings or flat SymPy `parse_expr` drops domain signatures (`f: [0, oo) -> R`), assumptions (`real=True`, `positive=True`), units (`degC`), probability conditioning (`Pr(A | B)`), multi-part dependencies, provenance, and lossless round-trip serialization across LaTeX / Content MathML / Word OMML.

## Candidates Considered
1. **Regex-expanded LaTeX -> direct SymPy `parse_expr` only**: Low maintenance overhead, fails to represent domain mappings, non-evaluatable proof targets, chained comparisons, and explicit failure taxonomy.
2. **External Node/ANTLR TeX grammar + MathML-first pipeline**: High build/runtime complexity across Windows/Linux, still requires mapping to Python/SymPy for symbolic verification.
3. **Unified `CanonicalMathIR` (`MathASTNode` tree + typed `MathObjectKind` + lossless Content MathML/LaTeX/OMML codecs + hardened SymPy lowering + 8-way `ParseDiagnosticCategory`)**: Pure Python/Pydantic zero-daemon architecture, preserving original source, cleaned LaTeX, canonical S-expression, sign-sensitive `structural_hash`, domain/assumptions/units, provenance, confidence, and deterministic Content MathML round-trip.

## Decision
Adopt **Option 3 (`mie.math_semantic.CanonicalMathIR`)** as the single canonical semantic layer between all input parsers (LaTeX, OMML, Content MathML, question multi-part stems) and downstream verification, retrieval indexing, knowledge graph matching, and independent candidate solving.
- Keep `latex_parser.validate_latex_safety` and Python AST node/complexity whitelists strict (`14/14` adversarial inputs remain blocked); allow `sp.Function` (`AppliedUndef`), chained `sp.And` comparisons, `sp.Derivative`, `sp.Integral`, `sp.Limit`, `sp.Sum`, `sp.Ne`, Greek symbols, and prefix applications (`\ln x`, `\sin 2x`) inside strictly bounded AST caps.
- Separate parsing into 8 explicit diagnostic classes so OCR corruption and non-math artifacts are never miscounted as parser errors or masked under generic `UNVERIFIABLE`.

## Consequences
- **Positive**: Enables loss-free LaTeX ↔ `CanonicalMathIR` ↔ Content MathML ↔ OMML normalization, exposes genuine structural diversity via `structural_hash`, and isolates real OCR corruption from grammar gaps.
- **Trade-off**: Adds ~1,200 LOC of deterministic grammar, codec, and IR tests; requires strict regression gating (`bench_math_2000.py` zero false positives + 5,500 real / 50,000 stress suites).

## Rollback Plan
`mie.math_engine.parse_math_expression` preserves backwards-compatible `ParsedMath` signatures; semantic IR layers wrap rather than break existing public contracts.
