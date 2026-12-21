# Phase IV-C — Typed Mathematical Reasoning Core & Authentic Retrieval Intelligence Report

**Repository:** `D:\workshop\vce-math-intelligence` (Branch: `feature/mathematical-intelligence-engine`)  
**Phase IV-B Baseline Commit:** `ad4768189c374321265418b714da2ceba7936582`  
**Contract Partner Repo (Read-Only):** `D:\workshop\vce-exam-classifier` (`main`, unmodified by MIE)  
**Canonical Corpus Snapshot:** `D:\workshop\vce-bank\contract-r45.jsonl` (`SHA256: 44052073a2c8ac66a078c069f92b0b79db71c7fb2d31bfa7adaa35859e3793bb`, Split v4: `10,893 = 9,350 dev + 1,543 val`)  
**Architecture Decision Record:** [ADR-012-typed-mathematical-reasoning-core-and-contract-v1-2.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-012-typed-mathematical-reasoning-core-and-contract-v1-2.md)  
**Co-Design Proposal:** [CONTRACT_V1_2_AND_SPATIAL_MATH_PROPOSAL.md](file:///D:/workshop/vce-math-intelligence/docs/handoff/CONTRACT_V1_2_AND_SPATIAL_MATH_PROPOSAL.md)  

> [!IMPORTANT]
> **Evaluation & Privacy Discipline:** All Phase IV-C parsing, attribution, reasoning, and retrieval diagnostics operated exclusively on Split v4 `dev` records (`9,350` records) and Claude's explicitly labeled `dev` human-reference sets (`screen_28`, `scan_oracle_54`, `native_layerb_85`). Split `val` (`1,543` records) stayed isolated in dedicated tables/FTS indexes, sealed splits (`holdout_sealed`, `blind_vcaa`, `blind_itute` — 222 VCE papers) were never opened or indexed, zero copyrighted question stems are persisted in committed files/reports, `admitted_for_generation` remains `0` on unverified `contract-r45.jsonl` imports, `real_teacher_approved = False`, and `live_api_used = False`.

---

## Executive Summary

| Deliverable / Dimension | Phase IV-B Baseline (`ad476818`) | Phase IV-C Verified Result | Delta / Status | Evidence Tier / Denominator Scope |
|---|---|---|---|---|
| **Frozen 5,600 Unique `dev` Formulas Parse** | `3,537 / 5,600` (`63.16%`, Wilson 95% CI `[0.6189, 0.6441]`) | `3,682 / 5,600` (`65.75%`, Wilson 95% CI `[0.6450, 0.6698]`, 75-paper cluster CI `[0.5716, 0.7480]`) | **`+145` (`+2.59%`)**; roundtrip `3,682/3,682` (`100%`) | Frozen `dev` `5,600` formulas (`75` papers, `p1b.json`) |
| **Independent Unseen `dev` Generalization (3,000)** | Not measured | `1,988 / 3,000` (`66.27%`, Wilson CI `[0.6455, 0.6794]`, 347-paper cluster CI `[0.6252, 0.7012]`) | **Generalizes without paper memorization**; `roundtrip=100%`, `P50=1.14ms` | `3,000` sampled deterministically (`seed=20261202`) from `415` disjoint `dev` papers / `26,945` unseen formulas |
| **1,200 Real `dev` Self-Equivalence Proofs** | `686 / 1,200` (`57.17%`), `514` failures | **`1,194 / 1,200` (`99.50%`)**, `0` false-positive bad proofs, remaining `6` = `incomplete_math_ir` | **`+508` (`+42.33%`)** | Controlled `1,200` parsed `dev` formulas (`p1c.json`) |
| **151-Case VCE Strict Proof & Counterexample Suite (`Categories A–G`)** | Not measured in IV-B | **`decided_accuracy = 1.0000`**, `false_positives = 0`, `false_negatives = 0`, `wrong_proof_rate = 0.0`, `domain_accuracy = 1.0`, `proof_coverage = 0.9205` (`139/151`, `12` safe abstentions) | **Zero false-positive proofs** | `76` true equiv + `75` math traps across 7 categories (`p1c.json`) |
| **Symbolic Benchmark (`bench_math_2000.py`)** | `2,100 / 2,100` (`1.0`), `14/14` blocked | **`2,100 / 2,100` (`1.0`)**, `0 FP`, `0 FN`, `14/14` adversarial blocked (`P50=6.01ms`, `P95=25.85ms`, `P99=59.06ms`) | **Zero regression** | Synthetic adversarial & edge verification suite |
| **Round 48 Visual Math GT Sets (`human_reference_semantic_parse`)** | `screen_28`: `26/28`, `scan_54`: `52/54`, `native_85`: n/a | **`screen_28`: `28/28` (`100%`)**, **`scan_54`: `54/54` (`100%`)**, **`native_layerb_85`: `84/85` (`98.82%`)** (`mav02q9_zbar` = `\overline{z}=` trailing `=`) | **`+4` on GT82** + fresh Layer B verified | **Human-reference LaTeX semantic parse only** (not end-to-end OCR) |
| **64-Query Stratified `dev` Paper Retrieval (`3,037` Qs / `171` Papers)** | `Adaptive-MathIR+MMR`: `Recall@10=0.5135`, `nDCG@10=0.4591`, `MRR=0.5475` (`Dense-SVD=0.5359`) | **`Phase4C-Typed-Hybrid-NoMMR`: `0.5698`**; **`+MMR`: `0.5682`** (`Pool@60=0.9812`, `nDCG@10=0.5033`, `MRR=0.5796`) vs live `Dense-SVD=0.5563` | **`+5.47%` over IV-B** (`+5.63% NoMMR`), **beats live Dense-SVD** | Internal stratified `dev` holdout (`p2.json`; not sealed blind test) |
| **P0 Trustworthy Baseline & Snapshot Invariance** | `10,893` records zero-loss; 53 tests (`95.05%`) | `export_dev_snapshot_manifest` invariant under `val` & `production` writes (`true`); 6 VCAA blueprints `cross_leaks=0`, `unadmitted_rag=0` | Preserved + **Contract v1.2** staleness & conflict fail-closed | Full pytest: **`73 passed`**, **`95.00%` coverage**, **`ruff` clean** |

---

## 1. Deliverable 1 — Typed Mathematical Reasoning Core (`CanonicalMathIR` v2.2 In-Place Upgrade)

Per [ADR-012](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-012-typed-mathematical-reasoning-core-and-contract-v1-2.md), MIE avoided spawning a competing `v3` parallel hierarchy and evolved the existing `CanonicalMathIR`, `MathASTNode`, parser, diagnostics, codecs, and verifier in place:

1. **Typed Value Sorts & Bound Scopes ([ir.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/ir.py))**: Added `MathValueType` (19 typed mathematical sorts: `scalar`, `real_scalar`, `complex_scalar`, `integer_scalar`, `vector`, `matrix`, `set`, `interval`, `function_rule`, `function_signature`, `mapping_transform`, `equation`, `identity`, `inequality`, `logical_proposition`, `probability_expr`, `distribution_spec`, `tuple_coords`, `derivation_continuation`), `AssumptionOrigin` (`explicit | inferred_from_operator | unknown`), `VariableBinding` (`free | bound_integral | bound_sum | bound_limit | bound_set_builder | function_arg | parameter`), `bound_variables`, `numeric_precision` (`exact_symbolic | mixed_decimal | approximate_relation`), and `conversion_warnings`.
2. **Honest Assumption Provenance ([parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/parser.py))**: Removed silent default `real=True` fabrication; `CanonicalMathIR.assumptions` now defaults to `["unconstrained"]` with `AssumptionOrigin.UNKNOWN` unless grounded explicitly (`x \in \mathbb{R}`, `z \in \mathbb{C}`, signature domain) or inferred from operators (`\ln`, `\sqrt`, inequalities, complex `i`, `\overline{z}`).
3. **Clean LaTeX Preservation vs SymPy Strings**: Fixed `CanonicalMathIR.cleaned_latex` to store sanitized LaTeX (`cleaned_body`) while storing lowered SymPy syntax only in `metadata["sympy_input_expr"]`, eliminating the serialization feedback loop that caused `514 / 1,200` Phase IV-B self-equivalence failures.

---

## 2. Deliverables 2 & 3 — Root-Cause Taxonomy of the 2,063 Unparsed Formulas & Systematic B/D Breakthrough

### 2.1 Why Phase IV-B Had 2,063 Unparsed Formulas (`5,600` Frozen Set)
Forensic structural bucketing (`task-2732` & `p1b.json`) decomposed the `2,063` unparsed `dev` items into four Phase IV-B attribution pools (`A=1,083`, `B=619`, `D=344`, `G=17`):

- **`D_math_semantic_error` (`344` -> `201` in Phase IV-C, `-143` or `-41.6%` error reduction)**: Dominated in IV-B by valid mathematical structures lacking lowering paths: function signatures (`f: D \to C`) & coordinate mappings (`(x,y) \to ...` / `\mapsto`), definite integrals with nested brace limits (`\int_{e^3}^{e^4}`, `[f(x)-g(x)]`) or numerator differentials (`\int \frac{dx}{...}`), set-builder notation (`\{x : -\pi \le x \le \pi\}`, `k \in J`), braced prime derivatives (`L^{'}(3)` triggering `'os'` safety false positives), and Symbol-font mojibake (`f:R"R`, `0\#x\#r`) previously misclassified as `SANDBOX_SAFETY_BLOCK`.
- **`B_structure_format_conversion_error` (`619` -> `515` in Phase IV-C, `-104` error reduction)**: Dominated by stacked tall Unicode bracket glyphs (`U+239B–U+23AD`, `168` total in 5,600; PDF multi-line parenthesis fragments), leaked MC option prefixes (`A.\quad ...`, `136` total — now isolated as `SOURCE_EXTRACTION_NON_MATH_ARTIFACT` rather than syntax crashes), unbalanced OCR delimiters (`154`), truncated trailing operators (`126`), spaced trig powers (`\cos ^{3}(x)`, `\cos 2(x+a)`), spaceless logs (`\log_e 5`, `10\log_e 5`), prefix combinations (`{}^{n}C_{r}`), `cis` / `Arg` / `Re` / `Im`, and symbolic percentages (`(p-4)\%`).
- **`A_document_extraction_error` (`1,104` in IV-C; attribution shifted slightly because `diagnostics.py` now accurately classifies Symbol-font mojibake `77` items and `leaked_mc_option_prefix` extraction noise instead of mislabeling mojibake as `SANDBOX_SAFETY_BLOCK`)** and **`G_evaluation_error` (`98`)**: Unparsed artifacts confirmed as non-mathematical extraction/table/option noise or genuine truncated expressions remain fail-closed rather than coerced into bogus SymPy guesses.
- Without raw PDF crop verification or human ground truth on `contract-r45.jsonl`, unparsed upstream extraction/conversion failures stay strictly **`SUSPECTED_*`** (`AttributionCertainty` 9-level enum, `confirmed_extraction_error = 0` without raw/human proof).

### 2.2 Frozen 5,600 Partition Conservation & 9-Level Certainty Breakdown (`p1b.json`)
- **Partition Conservation**: `clean_no_fault (3,682) + attributed_total (1,918) = 5,600` (`conservation_exact = true`).
- **Diagnostics (`5,600`)**: `valid_parsed = 3,682`, `malformed_latex_syntax = 1,092`, `semantic_lowering_error = 436`, `source_extraction_non_math_artifact = 166`, `sandbox_safety_block = 145`, `ocr_or_font_encoding_corruption = 77`, `unsupported_math_syntax = 2`.
- **9-Level Certainty (`1,918` attributed)**: `suspected_extraction_error = 1,202`, `suspected_conversion_error = 511`, `suspected_semantic_error = 181`, `confirmed_semantic_error = 19`, `confirmed_conversion_error = 4`, `unsupported_math_structure = 1`.
- **Typed IR Value Types on Parsed `3,682`**: `scalar=1,447`, `equation=843`, `function_rule=512`, `interval=159`, `inequality=149`, `complex_scalar=129`, `tuple_coords=123`, `probability_expr=102`, `set=77`, `logical_proposition=63`, `function_signature=40`, `vector=21`, `derivation_continuation=12`, `matrix=3`, `mapping_transform=2`. Bound variables captured on `98` formulas (`assumption_origin`: `explicit=477`, `inferred_from_operator=212`, `unknown=2,993`).

---

## 3. Deliverables 4 & 5 — Controlled 5,600 Comparison & Independent Unseen 3,000 `dev` Generalization

| Dataset / Scope | Parsed / Total | Raw Rate | Wilson 95% CI | Paper-Cluster Bootstrap 95% CI | Structural-Hash Dedup Rate | Roundtrip Rate | Latency (`P50 / P95 / P99`) |
|---|---|---|---|---|---|---|---|
| **Frozen 5,600 `dev` (Phase IV-B)** | `3,537 / 5,600` | `63.16%` | `[0.6189, 0.6441]` | n/a | — | — | — |
| **Frozen 5,600 `dev` (Phase IV-C)** | **`3,682 / 5,600`** | **`65.75%`** | `[0.6450, 0.6698]` | `[0.5716, 0.7480]` (`75` papers) | `56.44%` (`2,485` unique parsed hashes) | **`100.0%` (`3,682/3,682`)** | `1.06 / 7.25 / 12.05 ms` |
| **Independent Unseen 3,000 `dev` (Phase IV-C)** | **`1,988 / 3,000`** | **`66.27%`** | `[0.6455, 0.6794]` | `[0.6252, 0.7012]` (`347` clustered / `415` disjoint papers, `26,945` pool) | `60.02%` (`1,519` unique parsed hashes) | **`100.0%` (`1,988/1,988`)** | `1.14 / 6.71 / 10.73 ms` |

The unseen `3,000`-formula rate (`66.27%`, cluster CI `[0.6252, 0.7012]`) matches and slightly exceeds the frozen `5,600` set (`65.75%`), confirming the `B`/`D` grammar generalizations transfer cleanly across unseen `dev` exam papers with zero per-paper overfit.

---

## 4. Deliverables 6, 7 & 8 — Exact 1,200 Self-Equivalence Fix, 151-Case Counterexample Suite & Typed Domain Verification

### 4.1 Exact Accounting of Phase IV-B `514 / 1,200` Self-Equivalence Non-Passes (`p1c.json`)

| Root Cause in Phase IV-B `514 / 1,200` | Phase IV-B Count | Phase IV-C Resolution | Phase IV-C Remaining Non-Proved (`6 / 1,200`) |
|---|---|---|---|
| SymPy `Eq(...)` re-parsed as `_fn_E * q * tuple` | `430` | Routed `verify_equivalence` via `parse_to_canonical_ir` keeping clean LaTeX (`cleaned_latex`) | `0` |
| `Interval.open(...)` blocked as Python attribute access | `46` | Same — `Interval` / `Union` / `Set` stay canonical LaTeX + `verify_ir_equivalence` | `0` |
| Unexpected EOF in multi-line SymPy `Piecewise`/`Matrix` repr | `23` | Same — structured piecewise/matrix preserved cleanly | `0` |
| Disallowed Python AST node `BitAnd` (`(0 <= x) & (x <= 1)`) | `10` | Same — chained comparisons preserved in clean LaTeX | `0` |
| Uninterpreted function / `Contains` insufficient sample points | `3` | Same + unified `_to_solution_set` & uninterpreted symbolic checks | `0` |
| Disallowed Compare / forbidden keyword + residual incomplete IR | `2` | Separated incomplete fragments cleanly | **`6` (`incomplete_math_ir`)** |
| **Total Self-Equivalence Passed** | **`686 / 1,200` (`57.17%`)** | — | **`1,194 / 1,200` (`99.50%`), `0` false-positive bad proofs** |

### 4.2 Authentic VCE Strict Proof & Counterexample Suite (`Categories A–G`, `151` Pairs)

| Category | Pairs (`T / F`) | True Positive | True Negative | False Positive | False Negative | Safe Abstained |
|---|---|---|---|---|---|---|
| **A. Representation / Form Equivalence** | `22` (`12 / 10`) | `12` | `9` | `0` | `0` | `1` |
| **B. Domain-Conditional Equivalence vs Asymmetry** | `22` (`11 / 11`) | `11` | `11` | `0` | `0` | `0` |
| **C. Real vs Complex Variable Typing** | `20` (`10 / 10`) | `10` | `10` | `0` | `0` | `0` |
| **D. Equation / Inequality Solution-Set Equivalence** | `22` (`10 / 12`) | `10` | `9` | `0` | `0` | `3` |
| **E. Condition, Sign, Exponent & Bound Traps** | `22` (`11 / 11`) | `10` | `9` | `0` | `0` | `3` |
| **F. Multi-Root, Extraneous Root & Uninterpreted Func** | `21` (`10 / 11`) | `8` | `10` | `0` | `0` | `3` |
| **G. Singularity, Undefined Point & Piecewise Boundary** | `22` (`11 / 11`) | `10` | `10` | `0` | `0` | `2` |
| **Total (`Categories A–G`)** | **`151` (`76 / 75`)** | **`71`** | **`68`** | **`0`** | **`0`** | **`12`** |

All 9 required strict proof metrics (`p1c.json`):
- **`proof_coverage`**: `0.9205` (`139 / 151`)
- **`decided_accuracy`**: **`1.0000` (`139 / 139`)**
- **`false_positives`**: **`0`**
- **`false_negatives`**: **`0`**
- **`wrong_proof_rate`**: **`0.0000`**
- **`abstention_rate`**: `0.0795` (`12 / 151` safely abstained when symbolic decidability cannot close)
- **`domain_accuracy`**: **`1.0000`** (`domain_false_positives = 0`)
- **`condition_retention_rate`**: `0.7586` (explicit domain strings/constraints/bound vars preserved cleanly; remaining non-retained items are pure tuple/equality forms where domain sits inline inside the SymPy relational tuple)
- **`severe_math_error_rate`**: **`0.0000`** (`P50=12.89ms`, `P95=81.83ms`, `P99=506.27ms`).

Key verifier safeguards ([verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py)): parse-preserved domain recovery (`_recover_cancelled_log_domain` catching SymPy auto-cancelled `e^{\ln(x)} -> x` and removable denominators `\frac{x(x-3)}{x-3} -> x`), `_to_solution_set` fixes for `sp.ConditionSet` / `sp.Ne` complement sets / `BooleanAtom` (`(x-3)^2 >= 0` -> `Reals` instead of `UniversalSet`), explicit `\mathbb{C}` complex domain resolution (`x^4-16=0, x \in \mathbb{C}` vs `(x-2)(x+2)=0, x \in \mathbb{C}` proved distinct), bound-variable alpha-normalization for integrals, complex `Re + i Im` expansion + grid falsification, and balanced-group Leibniz derivative operators `\frac{d}{dx}(...)`.

---

## 5. Deliverables 9 & 10 — Claude Round 48 Spatial Math Reference & Contract v1.2 Co-Design

1. **Round 48 Reference Evaluation (`p1d.json`, strictly `human_reference_semantic_parse`, NOT end-to-end OCR)**:
   - **`screen_28_dev`**: **`28 / 28` (`100.0%`)**, Wilson CI `[0.8794, 1.0000]`, roundtrip `28 / 28` (fixed `\left|\int_{-3}^{5}f(x)dx\right|` via tight differential boundary regex).
   - **`scan_oracle_54_dev`**: **`54 / 54` (`100.0%`)**, Wilson CI `[0.9336, 1.0000]`, roundtrip `54 / 54` (fixed `10\log_{e}5` via space-padded log lowering).
   - **`native_layerb_85_dev` (fresh Layer B `dev` papers)**: **`84 / 85` (`98.82%`)**, Wilson CI `[0.9363, 0.9979]`, roundtrip `84 / 84`; the sole non-parsed entry `mav02q9_zbar` (`"\overline{z}="`) is a genuinely incomplete expression missing its RHS, rightly diagnosed as `malformed_latex_syntax`.
   - Regression boundary note: The `61`-item `formula-review-2026-12-02.json` remains regression evidence only (not blind generalization).
2. **Contract v1.2 Co-Design ([CONTRACT_V1_2_AND_SPATIAL_MATH_PROPOSAL.md](file:///D:/workshop/vce-math-intelligence/docs/handoff/CONTRACT_V1_2_AND_SPATIAL_MATH_PROPOSAL.md))**:
   - Implemented optional backward-compatible `contract_minor == 2` admission validation ([admission.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/admission.py)) and 9-part identity/version fields on `FormulaCandidateEvidence` & `FormulaEvidenceRecord` ([schemas.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/schemas.py), [claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py)): `occurrence_id`, `source_anchor`, `content_fingerprint`, `structural_fingerprint`, `localisation`, `extraction_meta`, `semantic_version`, `verification_version`, `bound_content_fingerprint`, `evidence_stale`.
   - Verified fail-closed behavior (`p1d.json`): `occurrence_id_preserved = true`, `source_anchor_preserved = true`, `staleness_detected_on_fingerprint_drift = true`, `candidate_conflict_flagged = true`, `ledger_abstention_forced_when_conflict = true`, `admitted_for_generation_count = 0`.

---

## 6. Deliverables 11 & 12 — Forensic Retrieval Decomposition & Ablation (`64` Queries / `171` `dev` Papers / `3,037` Questions)

> **Scope Label:** Internal stratified `dev`-split paper holdout (`171` papers / `3,037` clean VCE `dev` questions), NOT a sealed blind external test (`val`, `holdout`, `blind_vcaa`, `blind_itute` untouched).

### 6.1 Forensic Root Cause of Phase IV-B's `98.75% Pool@60` -> `51.35% Recall@10` Drop
1. Phase IV-B's `Adaptive-MathIR` routing disabled `Dense-SVD` (`use_dense = False`) on all `29` queries with LaTeX/math syntax, cutting off SVD semantic recall (`89.84%` Pool@60 alone).
2. `extract_math_structural_tokens` ran with `use_sympy=False` and zero `CanonicalMathIR` type/operator extraction (`ir_kind:*`, `ir_type:*`, `ir_op:*`, `ir_dom:*`).
3. `extract_core_terms` treated TeX layout commands (`frac`, `int`, `mid`, `mathbb`, `mathrm`, `dx`) as lexical terms, causing `0.25x` core-term coverage penalties when matched docs used verbal phrasing or different notation.
4. A `0.08x` cross-calculus `has_integral` vs `has_derivative` veto penalized authentic multi-part VCE calculus stems asking both differentiation and integration.
5. `FORMULA_STRUCTURAL` previously conflated pure formulas with mixed concept+formula queries (`25 / 64` queries in `p2.json` now route through `QueryIntent.MIXED_CONCEPT_FORMULA`).

### 6.2 Ablation Table (`p2.json`)

| Retrieval Mode | Recall@10 | PoolRecall@60 | nDCG@10 | MRR | PaperDiv@10 | ContentDiv@10 | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| **BM25** | `0.3635` | `0.6906` | `0.3183` | `0.3849` | `0.8641` | `1.0000` | `6.26` | `11.45` | `25.03` |
| **Typed-MathIR-Only** | `0.4167` | `0.8193` | `0.3919` | `0.5370` | `0.7906` | `0.9375` | `4.39` | `7.87` | `10.33` |
| **BM25 + Typed-MathIR** | `0.4479` | `0.9672` | `0.3923` | `0.5275` | `0.8484` | `1.0000` | `7.97` | `15.35` | `26.14` |
| **BM25 + Dense** | `0.4797` | `0.8484` | `0.4371` | `0.5178` | `0.8656` | `1.0000` | `7.03` | `15.26` | `20.91` |
| **Static-Hybrid-MMR** | `0.5255` | `0.9344` | `0.4935` | **`0.5997`** | `0.8781` | `1.0000` | `9.31` | `16.33` | `26.06` |
| **Dense-SVD (Phase IV-C Docs)** | `0.5563` | `0.8984` | **`0.5128`** | `0.5692` | `0.8672` | `1.0000` | `3.65` | `6.40` | `10.66` |
| *Phase IV-B Adaptive+MMR (Frozen Ref)* | *0.5135* | *n/a* | *0.4591* | *0.5475* | *0.8906* | *1.0000* | *8.27* | *13.46* | *n/a* |
| **Phase4C-Typed-Hybrid-NoMMR** | **`0.5698`** | **`0.9812`** | `0.5048` | `0.5764` | `0.8906` | `1.0000` | `8.77` | `16.45` | **`18.55`** |
| **Phase4C-Typed-Hybrid+MMR** | **`0.5682`** | **`0.9812`** | `0.5033` | `0.5796` | **`0.8906`** | **`1.0000`** | `8.71` | `14.91` | `27.26` |

- **Per-family `Recall@10` (`Phase4C-Typed-Hybrid+MMR`)**: `gm_transition=0.8333` (`|R|=3`), `sm_ode=0.7625` (`|R|=53`), `piecewise=0.7125` (`|R|=51`), `log_domain=0.7000` (`|R|=17`), `exp_neg_int=0.6250` (`|R|=2`), `stationary_deriv=0.4625` (`|R|=13`), `sm_complex=0.2375` (`|R|=17`), `cond_prob=0.2125` (`|R|=19`).
- Note why `Static-Hybrid-MMR` scores slightly higher top-1 `MRR` (`0.5997` vs `0.5796`) while trailing on `Recall@10` (`0.5255` vs `0.5682`) and `Pool@60` (`0.9344` vs `0.9812`): intent routing + core-term normalization pulls deeper relevant non-exact matches into Ranks 2–10 (`+0.0427 Recall@10` over Static-Hybrid-MMR and `+0.0547` over Phase IV-B). Remaining low recall on `cond_prob` (`0.2125`) and `sm_complex` (`0.2375`) occurs where stem definitions rely on tabular distributions/diagrams or prose phrasing with generic variable names rather than explicit `\Pr(... \mid ...)` / `Argand` keywords.

---

## 7. Deliverable 13 — Latency, Throughput, Security, Footprint & Maintainability

- **Latency (`p1b`, `p1c`, `p2`, `bench_math_2000`)**: Formula IR lowering `P50=1.06ms / P95=7.25ms / P99=12.05ms`; strict symbolic/counterexample proof `P50=12.89ms / P95=81.83ms / P99=506.27ms` (`bench_math_2000` `P50=6.01ms / P95=25.85ms / P99=59.06ms`); `3,037`-question hybrid retrieval `P50=8.71ms / P95=14.91ms / P99=27.26ms`.
- **Sandbox Security & Epistemic Boundaries**: `validate_latex_safety` & `SandboxedMathVerifier` blocked `14 / 14` adversarial payloads; `verify_equivalence` preserves `UnsafeMathInputError` propagation (HTTP `400` in [app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py), `("unsafe", ...)` in [sandbox.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/sandbox.py)) while `verify_ir_equivalence` returns `UNVERIFIABLE + SANDBOX_BLOCKED`.
- **Snapshot Invariance & Exam Boundaries (`p0.json`)**: `export_dev_snapshot_manifest()` digest `dd6f2b51617212b49df2673db5af79c65f56d4018ddcd647a4e9d83797b8100b` remained invariant (`true`) across `val` & `production` ingestion; all 6 assembled mock exams had `cross_question_leaks_count = 0`, `unadmitted_rag_records_used = 0`, `real_teacher_approved = False`, `live_api_used = False`.
- **Code Quality & Coverage**: `ruff check src tests benchmarks` -> **`All checks passed!`**; full pytest suite -> **`73 passed`**, **`95.00%` line coverage** across `8,820` statements (`>= 95%` fail-under gate).

---

## 8. Deliverable 14 — Unsolved Problems & Next-Stage Priorities

1. **Upstream Visual Layout Noise (`5,600` frozen set)**: `168` `tall_unicode_bracket_glyphs`, `136` `leaked_mc_option_prefix_dot_quad`, and `126` `truncated_dangling_operator` remain unparsed upstream artifacts requiring Claude's Contract v1.2 visual crop/font evidence before semantic lowering can safely accept them.
2. **Condition Retention in Comma-Glued Expressions**: `condition_retention_rate = 0.7586` (`p1c.json`); comma-separated conditions like `, x \ne 1` are verified safely inside SymPy tuple evaluation rather than always lifted into `CanonicalMathIR.domain_str`. Lifting structured comma clauses into `CanonicalMathIR.domain_constraints` without breaking multi-equation tuples `(x, y)` is a clean next-stage refinement.
3. **Dense-SVD Replacement & Cross-Encoder Reranking (`p2.json`)**: `Phase4C-Typed-Hybrid` improved `Recall@10` from `0.5135` to `0.5682–0.5698` while achieving `0.9812 Pool@60`, exposing a `+41%` ranking gap (`0.9812 -> 0.5682`) due to TF-IDF SVD ranking limits on `cond_prob` and `sm_complex`. A lightweight mathematical bi-encoder / cross-encoder over the `Pool@60` candidate set (`0.9812` recall ceiling) is the highest-leverage next step.
4. **Live End-to-End OCR & Blind Held-Out Acceptance**: Sealed blind VCE splits (`222` papers), teacher evaluation approvals (`real_teacher_approved = False`), and live paid LLM benchmarks (`live_api_used = False`) remain intentionally deferred until explicit owner authorization.
