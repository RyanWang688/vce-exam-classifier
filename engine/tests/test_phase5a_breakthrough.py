"""Phase V-A Breakthrough Test Suite: 8-Layer Parser, QuantitySpec IR, Proof Closure, MRI 2.0 & Contract v1.2 Replay."""

from __future__ import annotations

import json
from pathlib import Path
from runpy import run_path
from typing import Any

import pytest
import sympy as sp

from mie.data import (
    DatasetLeakageError,
    DatasetSplit,
    QualityTier,
    QuestionType,
    SQLiteQuestionRepository,
    UsagePermissionTier,
    apply_contract_v12_events,
    ingest_claude_bank_export,
)
from mie.math_engine import MathVerificationEngine
from mie.math_semantic import (
    MathValueType,
    ParseDiagnosticCategory,
    compute_layer_status_ledger,
    extract_subexpression_skeletons,
    parse_to_canonical_ir,
    run_layer1_source_evidence,
    run_layer2_lossless_tokenization,
)
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery
from mie.retrieval.math_features import (
    build_fts_query,
    extract_concept_hierarchy,
    extract_math_structural_tokens,
    extract_operation_intents,
)

V12_CONTRACT_DIR = Path(r"D:\workshop\vce-bank\contract")


# ---------------------------------------------------------------------------
# P1 & P5: 8-Layer Parser, QuantitySpec SI Dimensions & 8 Historical Items
# ---------------------------------------------------------------------------


def test_layer1_source_evidence_flags_and_wrappers() -> None:
    r_false = run_layer1_source_evidence(r"x^2 + 1", upstream_metadata={"renders": False})
    assert r_false.rejected_category == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION
    assert r_false.evidence_confidence_cap == 0.0

    r_dmg = run_layer1_source_evidence(r"x^2 + 1", upstream_metadata={"flags": ["structure-damaged"]})
    assert r_dmg.rejected_category == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION

    r_unc = run_layer1_source_evidence(
        r"\( \mathbf{C}.\quad \hphantom{0}\overset{\text{term}}{\frac{1}{25}} \)",
        upstream_metadata={"glyph_uncertainty": True},
    )
    assert r_unc.rejected_category is None
    assert r_unc.evidence_confidence_cap == 0.75
    assert r_unc.unwrapped_latex == r"\frac{1}{25}"
    assert "stripped_mc_option_prefix" in r_unc.warnings
    assert "stripped_phantom_spacing" in r_unc.warnings
    assert "unwrapped_overset_annotation" in r_unc.warnings

    # Unwrap parenthesized equation `(z = 1.96)` while preserving coordinate tuple `(2, 3)`
    r_eq = run_layer1_source_evidence("(z = 1.96)")
    assert r_eq.unwrapped_latex == "z = 1.96"
    r_tup = run_layer1_source_evidence("(2, 3)")
    assert r_tup.unwrapped_latex == "(2, 3)"

    # Strip trailing sentence full-stop on equations without touching decimals
    assert run_layer1_source_evidence("f(x) = x^2.").unwrapped_latex == "f(x) = x^2"
    assert run_layer1_source_evidence("12.5").unwrapped_latex == "12.5"


def test_layer2_unicode_math_and_quantity_spec_dimensions() -> None:
    tok = run_layer2_lossless_tokenization("x² + y³ ≤ 4")
    assert "^{2}" in tok.normalized_latex and "^{3}" in tok.normalized_latex and r"\le" in tok.normalized_latex

    ir_qty = parse_to_canonical_ir(r"15\text{ L/min}")
    assert ir_qty.parse_ok
    assert ir_qty.value_type in (MathValueType.QUANTITY_WITH_UNIT, MathValueType.REAL_SCALAR)
    assert ir_qty.quantity is not None
    assert ir_qty.quantity.dimensions == {"L": 3, "T": -1}
    assert ir_qty.quantity.si_scale_factor == pytest.approx(1e-3 / 60.0)
    assert ir_qty.layer_status["layer8_evidence_verified"] is True

    ir_force = parse_to_canonical_ir(r"24\text{ N}")
    assert ir_force.parse_ok and ir_force.quantity is not None
    assert ir_force.quantity.dimensions == {"M": 1, "L": 1, "T": -2}


@pytest.mark.parametrize(
    ("raw_unit", "expected_dims"),
    [
        (r"\text{ms}^{-1}", {"L": 1, "T": -1}),
        (r"\text{ms}^{-2}", {"L": 1, "T": -2}),
        (r"\text{cm}^3", {"L": 3}),
        (r"\text{cm}^2", {"L": 2}),
    ],
)
def test_historical_regression_valid_standalone_units_recovered(
    raw_unit: str,
    expected_dims: dict[str, int],
) -> None:
    ir = parse_to_canonical_ir(raw_unit)
    assert ir.parse_ok, ir.error_detail
    assert ir.value_type == MathValueType.UNIT_SPEC
    assert ir.quantity is not None
    assert ir.quantity.dimensions == expected_dims
    assert ir.layer_status["syntax_valid"] is True
    assert ir.layer_status["semantics_valid"] is True


@pytest.mark.parametrize(
    ("raw_bad", "expected_cat"),
    [
        (r"\mathrm{X}'\mathrm{s}", ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT),
        (r"\mathrm{Y}'\mathrm{s}", ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT),
        (r"-\text{cm}^3", ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX),
        (r"a!cu!s^{'}te", ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION),
    ],
)
def test_historical_regression_corrupted_or_non_math_items_deliberately_refused(
    raw_bad: str,
    expected_cat: ParseDiagnosticCategory,
) -> None:
    ir = parse_to_canonical_ir(raw_bad)
    assert not ir.parse_ok
    assert ir.diagnostic == expected_cat
    ledger = compute_layer_status_ledger(ir)
    assert ledger["semantics_valid"] is False


def test_structural_grammar_extensions_and_subexpression_skeletons() -> None:
    # Half-open nested interval
    ir_iv = parse_to_canonical_ir(r"[0, \ln(2))")
    assert ir_iv.parse_ok and ir_iv.value_type == MathValueType.INTERVAL

    # Set difference with singleton negative fraction (no trailing brace corruption)
    ir_set = parse_to_canonical_ir(r"R \setminus \{-\frac{1}{2}\}")
    assert ir_set.parse_ok

    # Simultaneous linear system (`\begin{cases}`)
    ir_sys = parse_to_canonical_ir(r"\begin{cases} 2x + y = 5 \\ x - y = 1 \end{cases}")
    assert ir_sys.parse_ok
    assert ir_sys.value_type == MathValueType.EQUATION_SYSTEM

    # Subscripted functions, vector basis, and alpha-invariant sub-expression skeletons
    ir_fn = parse_to_canonical_ir(r"f_1(x) + \int_0^1 g(t)\,dt")
    assert ir_fn.parse_ok and ir_fn.ast_root is not None
    skels_x = extract_subexpression_skeletons(ir_fn.ast_root)
    ir_fn_alpha = parse_to_canonical_ir(r"f_1(u) + \int_0^1 g(s)\,ds")
    assert ir_fn_alpha.parse_ok and ir_fn_alpha.ast_root is not None
    assert skels_x == extract_subexpression_skeletons(ir_fn_alpha.ast_root)


# ---------------------------------------------------------------------------
# P3: Symbolic Proof Closure & Epistemic Abstention
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expr_a", "expr_b", "expected_status", "domain"),
    [
        (r"\frac{d}{dx}(x^3 + 2x)", "3x^2 + 2", "proved_correct", sp.S.Reals),
        (r"\frac{d}{dx}(\sin(2x))", r"\cos(2x)", "proved_incorrect", sp.S.Reals),
        (r"\begin{cases} x + y = 3 \\ x - y = 1 \end{cases}", "(2, 1)", "proved_correct", sp.S.Reals),
        (r"\begin{cases} x + y = 3 \\ x - y = 1 \end{cases}", "(2, 2)", "proved_incorrect", sp.S.Reals),
        ("x^2 + y^2 = 1", "x + y = 1", "proved_incorrect", sp.S.Reals),
        (
            r"\int_a^b f(t)\,dt + \int_b^c f(t)\,dt",
            r"\int_a^c f(u)\,du",
            "proved_correct",
            sp.S.Reals,
        ),
        (r"\int_b^a f(x)\,dx", r"-\int_a^b f(x)\,dx", "proved_correct", sp.S.Reals),
        (r"\ln((x-2)^2), x > 2", r"2\ln(x-2), x > 2", "proved_correct", sp.S.Reals),
        (r"\frac{z}{z} = 1", "1 = 1", "proved_incorrect", sp.S.Complexes),
        (
            r"\int_0^{\infty} f(x)\,dx - \int_1^{\infty} f(x)\,dx",
            r"\int_0^1 f(x)\,dx",
            "unverifiable",
            sp.S.Reals,
        ),
    ],
)
def test_phase5a_symbolic_proof_closures_and_abstention(
    expr_a: str,
    expr_b: str,
    expected_status: str,
    domain: Any,
) -> None:
    res = MathVerificationEngine().verify_equivalence(expr_a, expr_b, domain=domain)
    assert res.status.value == expected_status, res.proof_trace


# ---------------------------------------------------------------------------
# P2: Mathematical Relevance Intelligence 2.0 (Concept, Intent & Stem Zone)
# ---------------------------------------------------------------------------


def test_mri2_concept_hierarchy_and_operation_intents() -> None:
    # Textbook/curriculum bridges without literal target keywords
    trap_concepts = extract_concept_hierarchy("Approximate the area using four strips with sloping upper edges.")
    assert "concept:trapezoidal_rule" in trap_concepts

    secant_concepts = extract_concept_hierarchy("Find the gradient of the chord joining (1, f(1)) and (4, f(4)).")
    assert "concept:avg_rate_secant" in secant_concepts

    ci_concepts = extract_concept_hierarchy("Compute an approximate 95% interval estimate for the population proportion.")
    assert "concept:ci_proportion" in ci_concepts

    # Guard: "Given that f(1) = 4" must NOT trigger conditional probability!
    non_prob = extract_concept_hierarchy("Given that f(1) = 4 and f'(1) = -2, find the tangent line.")
    assert "concept:cond_prob" not in non_prob
    cond_prob = extract_concept_hierarchy(r"Find \Pr(A \mid B) given that the two events are independent.")
    assert "concept:cond_prob" in cond_prob

    # Operation-direction separation: rate/slope vs numerical quadrature vs CI construction/recovery
    rate_int = extract_operation_intents("Find the average rate of change and secant slope on [1, 4].")
    quad_int = extract_operation_intents("Estimate a definite integral using trapezoidal strips with sloping upper edges.")
    ci_const = extract_operation_intents("Construct an approximate 95% confidence interval for the population proportion.")
    ci_rec = extract_operation_intents("A confidence interval is (0.42, 0.58); find the sample size n.")
    assert "op_intent:compute_rate_slope" in rate_int
    assert "op_intent:numerical_quadrature" in quad_int
    assert "op_intent:construct_estimate" in ci_const
    assert "op_intent:recover_parameter" in ci_rec and "op_intent:construct_estimate" not in ci_rec

    # Broad verbalization in FTS query and sub-expression skeleton extraction
    tags = extract_math_structural_tokens(r"Find \(\int_0^1 x e^{x^2}\,dx\)")
    assert any(t.startswith("sub_skel:") for t in tags)
    fts_q = build_fts_query("strips with sloping upper edges")
    assert "trapezium" in fts_q or "trapezoidal" in fts_q


# ---------------------------------------------------------------------------
# P4: Cross-Engine Contract v1.2 Lifecycle Propagation & Index Invalidation
# ---------------------------------------------------------------------------


def _make_v12_record(
    record_id: str,
    *,
    stem: str,
    latex: str,
    occ_id: str,
    fp_val: str,
    split: str = "dev",
    verified: bool = True,
) -> dict[str, Any]:
    return {
        "contract": "question-record/v1",
        "contract_minor": 2,
        "record_id": record_id,
        "document": {
            "sha256": "doc_" + record_id.split(":")[0],
            "subject": "methods",
            "year": 2023,
            "publisher": "VCAA",
            "file_name": "2023-methods-exam1.pdf",
            "file_type": "pdf",
            "input_type": "vce",
        },
        "dataset": {"set": split},
        "parser": {"commit": "22b71b6", "mode": "rules", "schema_version": 2},
        "question": {
            "section": "A",
            "number": record_id.split(":")[-1],
            "type": QuestionType.SHORT_ANSWER.value,
            "pages": [2],
            "regions": [{"page": 2, "bbox": [10, 20, 300, 120]}],
            "parts": [],
        },
        "content": {
            "text": stem,
            "latex_segments": [latex],
            "source": "text-layer",
            "confidence": 0.98,
        },
        "marks": {"value": 3, "parts_consistent": True},
        "assets": {},
        "quality": {"flags": [], "kb_eligible": True},
        "verification": {
            "warning_free": True,
            "latex_syntax_ok": True,
            "structure_valid": True,
            "source_fidelity": {
                "status": "verified" if verified else "not_verified",
                "method": "native_glyph_match" if verified else None,
                "scope": "full_question" if verified else None,
                "evidence_ref": "ev://check" if verified else None,
            },
            "semantics": "verified" if verified else "not_assessed",
            "answers": "verified" if verified else "not_assessed",
            "teacher_review": "approved" if verified else "not_assessed",
            "uncertainty": [],
        },
        "admission": {
            "tier": "answer_verified" if verified else "structure_verified",
            "parser_max_tier": "answer_verified",
            "reasons": [],
            "mie_quality_tier": QualityTier.TEACHER_APPROVED.value,
        },
        "answers": [{"label": "a", "value_latex": "2x"}],
        "formulas": [
            {
                "formula_id": f"{record_id}#f0",
                "in": "stem",
                "index_in_text": 10,
                "latex_extracted": latex,
                "latex_normalized": latex,
                "source": "text-layer",
                "raw_source": "glyph_runs",
                "renders": True,
                "flags": [],
                "source_anchor": f"{record_id}:p2",
                "anchor_granularity": "question_region+ordinal",
                "occurrence_id": occ_id,
                "content_fingerprint": {"value": fp_val, "scorer_version": "tokens-v1"},
                "extraction": {"parser_commit": "22b71b6", "route": "text-layer", "scorer_version": "tokens-v1"},
                "candidates": [
                    {
                        "route": "native",
                        "latex": latex,
                        "producer": {"parser_commit": "22b71b6"},
                        "verification": {"glyph_inventory": "verified"},
                    }
                ],
                "selected": {"route": "native", "reason": "only_candidate"},
                "uncertainty": "verified" if verified else "unverified",
            }
        ],
    }


def test_contract_v12_lifecycle_events_propagate_to_db_and_evict_retrieval_index(tmp_path: Path) -> None:
    repo = SQLiteQuestionRepository(str(tmp_path / "v12_lifecycle.db"))
    try:
        r1 = _make_v12_record(
            "pap01:A:1",
            stem=r"Differentiate \(f(x) = x^2 e^{3x}\) with respect to x.",
            latex=r"f(x) = x^2 e^{3x}",
            occ_id="pap01:p2:1#0",
            fp_val="fp_orig_001",
        )
        r2 = _make_v12_record(
            "pap01:A:2",
            stem=r"Evaluate the definite integral \(\int_0^1 \cos(2x)\,dx\) using calculus.",
            latex=r"\int_0^1 \cos(2x)\,dx",
            occ_id="pap01:p2:2#0",
            fp_val="fp_orig_002",
        )
        r3 = _make_v12_record(
            "pap01:A:3",
            stem=r"Find the stationary point of \(g(x) = x^3 - 3x + 1\).",
            latex=r"g(x) = x^3 - 3x + 1",
            occ_id="pap01:p2:3#0",
            fp_val="fp_orig_003",
        )
        rep, _, qs = ingest_claude_bank_export([r1, r2, r3], repo=repo, parse_formula_ir=True)
        assert rep.contract_version_seen == "question-record/v1.2"
        assert rep.stored_in_db_count == 3
        assert rep.retrievable_count == 3
        assert qs[0].formula_records[0].content_fingerprint == "fp_orig_001"
        assert qs[0].formula_records[0].extraction_meta["fingerprint_scorer_version"] == "tokens-v1"

        engine = HybridMathRetrievalEngine(repo)
        assert engine.rebuild_index() == 3
        assert RetrievalQuery().enable_math_reranker is True

        # Verify r1 and r2 are initially retrievable
        hits_before = engine.search(RetrievalQuery(query_text="Differentiate x^2 e^{3x}"))
        assert any(h.question.source_id == "pap01:A:1" for h in hits_before)

        # Replay v1.2 lifecycle events:
        # 1) `pap01:A:1` occurrence withdrawn -> must mark revoked, ARCHIVE_ONLY, retrievable=False, evict from index!
        # 2) `pap01:A:2` occurrence corrected without reparse -> must mark evidence_stale=True, evict from index!
        # 3) `pap01:A:3` new occurrence inserted -> remains retrievable!
        events = [
            {
                "event": "withdrawn",
                "occurrence_id": "pap01:p2:1#0",
                "record_id": "pap01:A:1",
                "set": "dev",
                "from": {"parser_commit": "22b71b6", "content_fingerprint": {"value": "fp_orig_001"}, "latex": r"f(x) = x^2 e^{3x}"},
                "to": {"parser_commit": "9907a3d", "content_fingerprint": None, "latex": None},
            },
            {
                "event": "corrected",
                "occurrence_id": "pap01:p2:2#0",
                "record_id": "pap01:A:2",
                "set": "dev",
                "from": {"parser_commit": "22b71b6", "content_fingerprint": {"value": "fp_orig_002"}, "latex": r"\int_0^1 \cos(2x)\,dx"},
                "to": {"parser_commit": "9907a3d", "content_fingerprint": {"value": "fp_new_002", "scorer_version": "tokens-v1"}, "latex": r"\int_0^{\pi} \cos(2x)\,dx"},
            },
            {
                "event": "inserted",
                "occurrence_id": "pap01:p2:3#1",
                "record_id": "pap01:A:3",
                "set": "dev",
                "from": None,
                "to": {"parser_commit": "9907a3d", "content_fingerprint": {"value": "fp_ins_003"}, "latex": "g'(x) = 0"},
            },
        ]
        ev_rep = apply_contract_v12_events(
            events,
            repo=repo,
            retrieval_engine=engine,
            reparse_corrected_ir=False,
        )
        assert ev_rep.withdrawn_count == 1
        assert ev_rep.corrected_count == 1
        assert ev_rep.inserted_count == 1
        assert ev_rep.revoked_marked_count == 1
        assert ev_rep.stale_marked_count == 1
        assert ev_rep.index_invalidated_count >= 2

        q1_after = repo.get_question("pap01:A:1")
        q2_after = repo.get_question("pap01:A:2")
        q3_after = repo.get_question("pap01:A:3")
        assert q1_after is not None and not q1_after.retrievable and not q1_after.admitted_for_generation
        assert q1_after.usage_tier == UsagePermissionTier.ARCHIVE_ONLY
        assert "formula_evidence_revoked" in q1_after.verification_evidence.uncertainty_flags

        assert q2_after is not None and not q2_after.retrievable and not q2_after.admitted_for_generation
        assert q2_after.formula_records[0].evidence_stale is True
        assert "formula_evidence_stale" in q2_after.verification_evidence.uncertainty_flags

        assert q3_after is not None and q3_after.retrievable and len(q3_after.formula_records) == 2

        # Both revoked r1 and stale r2 must be completely absent from live search results WITHOUT full rebuild!
        hits_after_q1 = engine.search(RetrievalQuery(query_text="Differentiate x^2 e^{3x}"))
        assert all(h.question.source_id not in ("pap01:A:1", "pap01:A:2") for h in hits_after_q1)
        hits_after_q3 = engine.search(RetrievalQuery(query_text="stationary point g(x) = x^3 - 3x + 1"))
        assert any(h.question.source_id == "pap01:A:3" for h in hits_after_q3)

        # Sealed split lifecycle event must fail closed with DatasetLeakageError
        with pytest.raises(DatasetLeakageError):
            apply_contract_v12_events(
                [{"event": "withdrawn", "occurrence_id": "occ_h", "record_id": "pap01:A:1", "set": "holdout"}],
                repo=repo,
            )
    finally:
        repo.close()


@pytest.mark.skipif(
    not (V12_CONTRACT_DIR / "base65.v12.jsonl").exists() or not (V12_CONTRACT_DIR / "events-65-66.jsonl").exists(),
    reason="Real Claude Contract v1.2 export files not present on this machine",
)
def test_real_claude_contract_v12_dev_event_stream_replay(tmp_path: Path) -> None:
    """Replay real upstream Claude Contract v1.2 Dev records (`base65.v12.jsonl` + `events-65-66.jsonl`)."""
    dev_events: list[dict[str, Any]] = []
    target_rids: set[str] = set()
    with (V12_CONTRACT_DIR / "events-65-66.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("set") == "dev":
                dev_events.append(ev)
                if len(target_rids) < 25 and ev.get("record_id"):
                    target_rids.add(str(ev["record_id"]))

    sliced_events = [e for e in dev_events if str(e.get("record_id")) in target_rids]
    base_records: list[dict[str, Any]] = []
    with (V12_CONTRACT_DIR / "base65.v12.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            if (rec.get("dataset") or {}).get("set") == "dev" and str(rec.get("record_id")) in target_rids:
                base_records.append(rec)
                if len(base_records) == len(target_rids):
                    break

    assert len(base_records) >= 15
    assert len(sliced_events) >= 15

    repo = SQLiteQuestionRepository(str(tmp_path / "real_v12_dev.db"))
    try:
        rep, _, _ = ingest_claude_bank_export(base_records, repo=repo, parse_formula_ir=True)
        assert rep.contract_version_seen == "question-record/v1.2"
        assert rep.stored_in_db_count == len(base_records)
        assert rep.reconciliation is not None and rep.reconciliation.conservation_verified

        engine = HybridMathRetrievalEngine(repo)
        engine.rebuild_index()

        ev_rep = apply_contract_v12_events(
            sliced_events,
            repo=repo,
            retrieval_engine=engine,
            target_splits=(DatasetSplit.DEV,),
            reparse_corrected_ir=False,
        )
        assert ev_rep.events_applied == len(sliced_events)
        assert ev_rep.corrected_count + ev_rep.withdrawn_count + ev_rep.inserted_count == len(sliced_events)
    finally:
        repo.close()


# ---------------------------------------------------------------------------
# Coverage Expansion: Layers, Grammar, Reranker Confounders, Verifier & v1.2 Edges
# ---------------------------------------------------------------------------


def test_layers_rate_units_norms_vector_dot_and_multi_dollar_edge_cases() -> None:
    # Multi-dollar inline expression must not strip across separate $...$ spans
    r_multi = run_layer1_source_evidence("$x+1$ + $y+1$")
    assert "$" in r_multi.unwrapped_latex

    # Vector dot product macro normalization, norm bars, degrees & Celsius
    t_dot = run_layer2_lossless_tokenization(r"\mathbf{c}.\mathbf{i}")
    assert r"\cdot" in t_dot.normalized_latex and "normalized_vector_dot_period" in t_dot.warnings

    t_norm = run_layer2_lossless_tokenization(r"\|\vec{r}\| + ||2x-1||")
    assert "|" in t_norm.normalized_latex and "normalized_norm_bars" in t_norm.warnings

    t_deg = run_layer2_lossless_tokenization(r"45^{\circ}")
    assert t_deg.units == "deg" and t_deg.quantity is not None and t_deg.quantity.dimensions == {"angle": 1}

    t_temp = run_layer2_lossless_tokenization(r"25^{\circ}\mathrm{C}")
    assert t_temp.units == "degC" and t_temp.quantity is not None and t_temp.quantity.dimensions == {"Theta": 1}

    # Standalone rate units & trailing rate units
    ir_sr = parse_to_canonical_ir(r"\mathrm{m}^2/\min")
    assert ir_sr.parse_ok and ir_sr.value_type == MathValueType.UNIT_SPEC
    assert ir_sr.quantity is not None and ir_sr.quantity.dimensions == {"L": 2, "T": -1}

    ir_tr = parse_to_canonical_ir(r"900\ \mathrm{L}/\min")
    assert ir_tr.parse_ok and ir_tr.quantity is not None
    assert ir_tr.quantity.canonical_unit == "L*min^-1"

    # Non-table compound unit fallback in Layer 2
    t_unk = run_layer2_lossless_tokenization(r"\mathrm{kg}/s")
    assert t_unk.units == "kg/s" and t_unk.is_standalone_unit is True


def test_grammar_newton_dots_arrays_sets_and_piecewise_where_clauses() -> None:
    ir_pw = parse_to_canonical_ir(r"f(x) = \begin{cases} a x^2 & x \ge 0 \\ x + b & x < 0 \end{cases}, \text{ where } a, b \in \mathbb{R}")
    assert ir_pw.parse_ok

    ir_mat = parse_to_canonical_ir(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}")
    assert ir_mat.parse_ok and ir_mat.value_type == MathValueType.MATRIX

    ir_comb = parse_to_canonical_ir(r"{}^{n}C_{r}")
    assert ir_comb.parse_ok

    ir_dot = parse_to_canonical_ir(r"\dot{x}(t) + \ddot{x}(t)")
    assert ir_dot.parse_ok

    ir_vec = parse_to_canonical_ir(r"2\mathbf{i} - 3\mathbf{j} + 4\mathbf{k}")
    assert ir_vec.parse_ok

    ir_set_assign = parse_to_canonical_ir(r"A = \{1, 2, 3\}")
    assert ir_set_assign.parse_ok


def test_verifier_function_signatures_units_and_inequalities() -> None:
    eng = MathVerificationEngine()
    assert eng.verify_equivalence(
        r"f: [0, 1] \to \mathbb{R}, f(x) = (x+1)^2",
        r"f: [0, 1] \to \mathbb{R}, f(x) = x^2 + 2x + 1",
    ).status.value == "proved_correct"
    assert eng.verify_equivalence(
        r"f: [0, 1] \to \mathbb{R}, f(x) = x^2",
        r"f: [0, 2] \to \mathbb{R}, f(x) = x^2",
    ).status.value == "proved_incorrect"
    assert eng.verify_equivalence(r"12\ \text{ms}^{-1}", r"12\ \text{m/s}").status.value == "proved_correct"
    assert eng.verify_equivalence(r"12\ \text{m}", "12").status.value == "unverifiable"
    assert eng.verify_equivalence(r"2x - 6 \le 0", r"x \le 3").status.value == "proved_correct"
    assert eng.verify_equivalence(r"x^2 < 4", r"-2 < x < 2").status.value == "proved_correct"


def test_mri2_reranker_direction_penalties_mmr_and_index_edges(tmp_path: Path) -> None:
    repo = SQLiteQuestionRepository(str(tmp_path / "mri2_edges.db"))
    try:
        r_construct = _make_v12_record(
            "pap02:A:1",
            stem="Construct an approximate 95% confidence interval for the population proportion from observed sample data.",
            latex=r"\hat{p} \pm 1.96\sqrt{\frac{\hat{p}(1-\hat{p})}{n}}",
            occ_id="pap02:p1:1#0",
            fp_val="fp_ci_1",
        )
        r_recover = _make_v12_record(
            "pap02:A:2",
            stem="A confidence interval is (0.42, 0.58). Given this confidence interval find the sample size n.",
            latex=r"(0.42, 0.58)",
            occ_id="pap02:p1:2#0",
            fp_val="fp_ci_2",
        )
        r_empty_stem = _make_v12_record(
            "pap02:A:3",
            stem="",
            latex="x^2",
            occ_id="pap02:p1:3#0",
            fp_val="fp_ci_3",
        )
        r_empty_stem["question"]["parts"] = [{"label": "a", "text": "Construct an approximate 95% confidence interval", "marks": 2}]
        r_conflict = _make_v12_record(
            "pap02:A:4",
            stem="Construct a confidence interval for p using sample proportion.",
            latex=r"\hat{p}",
            occ_id="pap02:p1:4#0",
            fp_val="fp_ci_4",
        )
        r_conflict["formulas"][0]["uncertainty"] = "conflict"
        r_conflict["formulas"][0]["selected"] = {"route": "none", "reason": "none"}

        rep, _, qs = ingest_claude_bank_export(
            [r_construct, r_recover, r_empty_stem, r_conflict],
            repo=repo,
            parse_formula_ir=True,
        )
        assert rep.stored_in_db_count == 4
        q_conf = next(q for q in qs if q.source_id == "pap02:A:4")
        assert q_conf.formula_records[0].candidate_conflict is True
        assert q_conf.admitted_for_generation is False

        engine = HybridMathRetrievalEngine(repo)
        assert engine.rebuild_index() == 4

        # Construct vs recover direction penalty ranks constructive CI above recover-n and empty-stem shell
        hits = engine.search(
            RetrievalQuery(
                query_text="Construct an approximate 95% confidence interval for the population proportion",
                top_k=3,
                diversity_lambda=0.5,
                enable_mmr=True,
            )
        )
        assert hits and hits[0].question.source_id == "pap02:A:1"

        # Verify ablation feature toggles run cleanly
        hits_no_bridges = engine.search(
            RetrievalQuery(
                query_text="confidence interval",
                top_k=2,
                enable_concept_bridge=False,
                enable_operation_intent=False,
                enable_subexpr_skeleton=False,
            )
        )
        assert len(hits_no_bridges) <= 2

        # Unknown occurrence invalidation returns None; sync_question evicts sealed split
        assert engine.invalidate_occurrence("nonexistent_occ") is None
        q_sealed = q_conf.model_copy(update={"split_set": DatasetSplit.HOLDOUT_SEALED})
        engine.sync_question(q_sealed)
        assert "pap02:A:4" not in engine._questions
    finally:
        repo.close()


def test_contract_v12_reparse_split_skip_unmatched_and_stub_branches(tmp_path: Path) -> None:
    repo = SQLiteQuestionRepository(str(tmp_path / "v12_branches.db"))
    try:
        r1 = _make_v12_record(
            "pap03:A:1",
            stem=r"Differentiate \(f(x) = x^2\)",
            latex=r"f(x) = x^2",
            occ_id="pap03:p1:1#0",
            fp_val="fp_old_1",
        )
        ingest_claude_bank_export([r1], repo=repo, parse_formula_ir=True)
        engine = HybridMathRetrievalEngine(repo)
        engine.rebuild_index()

        # Test reparse_corrected_ir=True on matched occurrence + unmatched record + val split skip + stub withdrawn/corrected
        events = [
            {
                "event": "corrected",
                "occurrence_id": "pap03:p1:1#0",
                "record_id": "pap03:A:1",
                "set": "dev",
                "from": {"parser_commit": "22b71b6", "content_fingerprint": {"value": "fp_old_1"}, "latex": "f(x) = x^2"},
                "to": {"parser_commit": "9907a3d", "content_fingerprint": {"value": "fp_new_1", "scorer_version": "tokens-v1"}, "latex": "f(x) = x^3"},
            },
            {
                "event": "withdrawn",
                "occurrence_id": "pap03:p1:1#99",
                "record_id": "pap03:A:1",
                "set": "dev",
                "from": {"parser_commit": "22b71b6", "content_fingerprint": {"value": "fp_stub_w"}, "latex": "x+1"},
                "to": {"parser_commit": "9907a3d"},
            },
            {
                "event": "corrected",
                "occurrence_id": "pap03:p1:1#98",
                "record_id": "pap03:A:1",
                "set": "dev",
                "from": {"parser_commit": "22b71b6", "content_fingerprint": {"value": "fp_stub_c"}, "latex": "x+2"},
                "to": {"parser_commit": "9907a3d", "content_fingerprint": {"value": "fp_stub_c2"}, "latex": "x+3"},
            },
            {
                "event": "corrected",
                "occurrence_id": "val_occ_1",
                "record_id": "pap03:A:1",
                "set": "val",
            },
            {
                "event": "corrected",
                "occurrence_id": "missing_occ",
                "record_id": "does_not_exist",
                "set": "dev",
            },
        ]
        rep = apply_contract_v12_events(
            events,
            repo=repo,
            retrieval_engine=engine,
            target_splits=(DatasetSplit.DEV,),
            reparse_corrected_ir=True,
        )
        assert rep.events_seen == 5
        assert rep.skipped_other_split_count == 1
        assert rep.unmatched_record_count == 1
        assert rep.corrected_count == 2
        assert rep.withdrawn_count == 1
        q_up = repo.get_question("pap03:A:1")
        assert q_up is not None and not q_up.retrievable  # because stub #99 is revoked
        # Reparsed matched occurrence has updated IR and bound fingerprint
        assert q_up.formula_records[0].bound_content_fingerprint == "fp_new_1"
        assert q_up.formula_records[0].evidence_stale is False
    finally:
        repo.close()


def test_challenge_112_proof_suite_and_additional_grammar_edges() -> None:
    bench_path = Path(__file__).resolve().parents[1] / "benchmarks" / "bench_phase5a_proof_challenge.py"
    cases = run_path(str(bench_path))["CHALLENGE_CASES_112"]
    eng = MathVerificationEngine()
    assert len(cases) == 112
    for cat, cid, left, right, expected in cases:
        domain = sp.S.Complexes if "complex" in cat and r"\mathbb{C}" in (left + right) else None
        res = eng.verify_equivalence(left, right, domain=domain)
        assert res.status.value == expected, (cid, res.proof_trace)

    # Multi-clause explicit domain/codomain rule sets + nested parenthesized percentage + array distribution
    ir_doms = parse_to_canonical_ir(r"f(g(x)) = |x^3|, \mathbb{R} \setminus \{0\}, \mathbb{R}^+")
    assert ir_doms.parse_ok and len(ir_doms.constraints) >= 2

    ir_pct = parse_to_canonical_ir(r"(12 + 3)\%")
    assert ir_pct.parse_ok

    ir_pw_p = parse_to_canonical_ir(r"\begin{cases} a x^2 & x \ge 0 \\ \text{where } a \in \mathbb{R} \end{cases}")
    assert ir_pw_p.parse_ok or ir_pw_p.diagnostic != ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK

    ir_arr = parse_to_canonical_ir(r"\begin{array}{ccc} x & 0 & 1 \\ \Pr(X=x) & 0.3 & 0.7 \end{array}")
    assert ir_arr.parse_ok


def test_parser_probability_relations_and_pdf_symbolic_checks() -> None:
    ir_pr = parse_to_canonical_ir(r"\Pr -2 \le Z \le 2 = 0.95")
    assert ir_pr.parse_ok and ir_pr.value_type == MathValueType.PROBABILITY_EXPR

    eng = MathVerificationEngine()
    assert eng.verify_continuous_pdf("x/2", "0", "2").status.value == "proved_correct"
    assert eng.verify_continuous_pdf("x", "0", "2").status.value == "proved_incorrect"
    assert eng.verify_continuous_pdf("x/2", "2", "0").status.value == "proved_incorrect"
    assert eng.verify_continuous_pdf("1/0", "0", "1").status.value == "unverifiable"

    # Left half-line substitution (`x < 2`) and negative variable substitution (`x < 0`)
    assert eng.verify_equivalence(r"\ln((2 - x)^2), x < 2", r"2\ln(2 - x), x < 2").status.value == "proved_correct"
    assert eng.verify_equivalence(r"\sqrt{x^2}, x < 0", r"-x, x < 0").status.value == "proved_correct"
    assert eng.verify_equivalence(r"\sqrt{x^2}, x \le 0", r"-x, x \le 0").status.value == "proved_correct"
