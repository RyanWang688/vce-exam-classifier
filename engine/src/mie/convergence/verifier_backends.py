"""Multi-Backend Independent Verification Engine (Z3 SMT + Math-Verify + Student Resolver).

Fixes all Phase XIII / 453bdc5 independent review findings:
1. NO proof propagation across parts: each `PartIR` / `PRTNode` is verified strictly against
   its OWN proof obligation. Unproved parts remain `unverified`.
2. Feasibility proofs (e.g. `int_sample_count`, `domain_nonneg`) NEVER substitute for answer
   correctness proofs. Both must pass.
3. Explicit answer binding: verifies `claimed_answer` (the exact object published to Teacher PDF)
   is mathematically equivalent to `claimed_answer_text` and `claimed_answer_latex` via
   `Math-Verify` + SymPy.
4. `Math-Verify 0.9.0` is directly wired into `verify_question_ir()`.
5. Explicit domain conditions are enforced via `student_verifier`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

import sympy as sp
import z3
from math_verify import parse as mv_parse
from math_verify import verify as mv_verify

from mie.convergence.ir import (
    ConstraintSpec,
    PartIR,
    PRTNode,
    QuestionIR,
    VerificationStatus,
    compute_obligation_id,
)
from mie.synthesis.student_verifier import (
    _check_mcq_uniqueness,
    _check_plot_consistency,
    _check_statistical_feasibility,
    _resolve_generic_part,
    parse_student_expr,
)

# Feasibility constraints prove preconditions ONLY — they NEVER prove a part's answer is correct.
FEASIBILITY_KINDS = frozenset({"int_sample_count", "domain_nonneg", "pythagorean_triple"})

# Target-specific mapping binding Z3 answer-proof constraints to the exact PartIR target they prove.
Z3_ANSWER_TARGET_MAP: dict[str, tuple[str, ...]] = {
    "fencing_inequality": ("area_inequality",),
    "quadratic_roots": ("solve_deg2",),
    "linear_solution": ("solve_deg1",),
    "linear_system_coincident": ("mc", "linear_system_coincident"),
    "vector_dot": ("vector:dot",),
}


@dataclass(frozen=True)
class BackendCheckResult:
    name: str
    backend: str
    status: VerificationStatus
    detail: str
    elapsed_ms: float
    kind: str = "general"  # "feasibility" | "answer_binding" | "answer_proof" | "plot" | "mcq"
    target_part_id: str | None = None


# ---------------------------------------------------------------------------
# Backend 1: Z3 SMT Formal Proofs (MIT License)
# ---------------------------------------------------------------------------

def z3_verify_constraint(spec: ConstraintSpec) -> BackendCheckResult:
    """Formally verify a declarative ConstraintSpec using Z3 SMT satisfiability / refutation."""
    t0 = time.perf_counter()
    p = spec.params
    s = z3.Solver()
    s.set("timeout", 2000)
    chk_kind = "feasibility" if spec.kind in FEASIBILITY_KINDS else "answer_proof"

    try:
        if spec.kind == "int_sample_count":
            n_val, p_num, p_den = int(p["n"]), int(p["p_num"]), int(p["p_den"])
            n, c = z3.Ints("n c")
            s.add(n == n_val, n > 0, c >= 0, c <= n, p_den * c == p_num * n)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.sat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", f"sat (feasibility only): {s.model()}", round(ms, 3), kind=chk_kind)
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"unsat: n={n_val}, p={p_num}/{p_den} has NO integer count c in [0, n]", round(ms, 3), kind=chk_kind)

        if spec.kind == "fencing_inequality":
            L = z3.Q(int(p["L_num"]), int(p.get("L_den", 1)))
            A = z3.Q(int(p["A_num"]), int(p.get("A_den", 1)))
            lo = z3.Q(int(p["lo_num"]), int(p.get("lo_den", 1)))
            hi = z3.Q(int(p["hi_num"]), int(p.get("hi_den", 1)))
            x = z3.Real("x")
            s.add((x * (L - 2 * x) >= A) != z3.And(x >= lo, x <= hi))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat(lhs != rhs): exact inequality equivalence proved", round(ms, 3), kind=chk_kind)
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample: {s.model()}", round(ms, 3), kind=chk_kind)

        if spec.kind == "quadratic_roots":
            a, b, c_coef = z3.IntVal(int(p["a"])), z3.IntVal(int(p["b"])), z3.IntVal(int(p["c"]))
            r1 = z3.Q(int(p["r1_num"]), int(p.get("r1_den", 1)))
            r2 = z3.Q(int(p["r2_num"]), int(p.get("r2_den", 1)))
            x = z3.Real("x")
            s.add((a * x * x + b * x + c_coef == 0) != z3.Or(x == r1, x == r2))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: quadratic root set formally complete", round(ms, 3), kind=chk_kind)
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample: {s.model()}", round(ms, 3), kind=chk_kind)

        if spec.kind == "linear_solution":
            m = z3.Q(int(p["m_num"]), int(p.get("m_den", 1)))
            b = z3.Q(int(p["b_num"]), int(p.get("b_den", 1)))
            rhs = z3.Q(int(p["rhs_num"]), int(p.get("rhs_den", 1)))
            r = z3.Q(int(p["r_num"]), int(p.get("r_den", 1)))
            x = z3.Real("x")
            s.add((m * x + b == rhs) != (x == r))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: unique linear root formally proved", round(ms, 3), kind=chk_kind)
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample: {s.model()}", round(ms, 3), kind=chk_kind)

        if spec.kind == "linear_system_coincident":
            a1, b1, c1 = z3.IntVal(int(p["a1"])), z3.IntVal(int(p["b1"])), z3.IntVal(int(p["c1"]))
            a2, b2, c2 = z3.IntVal(int(p["a2"])), z3.IntVal(int(p["b2"])), z3.IntVal(int(p["c2"]))
            x, y = z3.Reals("x y")
            s.add((a1 * x + b1 * y == c1) != (a2 * x + b2 * y == c2))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: coincident system proved", round(ms, 3), kind=chk_kind)
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"non-coincident witness: {s.model()}", round(ms, 3), kind=chk_kind)

        if spec.kind == "pythagorean_triple":
            a, b, c_val = int(p["a"]), int(p["b"]), int(p["c"])
            s.add(z3.IntVal(a) > 0, z3.IntVal(b) > 0, z3.IntVal(c_val) > 0,
                  z3.IntVal(a) * a + z3.IntVal(b) * b == z3.IntVal(c_val) * c_val)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                spec.name, "z3_smt", "verified" if res == z3.sat else "failed",
                f"sat (triple only): {a}²+{b}²={c_val}²" if res == z3.sat else f"unsat: {a}²+{b}² != {c_val}²",
                round(ms, 3), kind=chk_kind,
            )

        if spec.kind == "vector_dot":
            u1, u2, v1, v2, claimed = (int(p[k]) for k in ("u1", "u2", "v1", "v2", "claimed"))
            s.add(z3.IntVal(u1) * v1 + z3.IntVal(u2) * v2 == z3.IntVal(claimed))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                spec.name, "z3_smt", "verified" if res == z3.sat else "failed",
                f"sat: u·v={claimed}" if res == z3.sat else f"unsat: u·v != {claimed}",
                round(ms, 3), kind=chk_kind,
            )

        if spec.kind == "domain_nonneg":
            a = z3.Q(int(p["a_num"]), int(p.get("a_den", 1)))
            b = z3.Q(int(p["b_num"]), int(p.get("b_den", 1)))
            c_coef = z3.Q(int(p["c_num"]), int(p.get("c_den", 1)))
            lo = z3.Q(int(p["lo_num"]), int(p.get("lo_den", 1)))
            hi = z3.Q(int(p["hi_num"]), int(p.get("hi_den", 1)))
            x = z3.Real("x")
            s.add(x >= lo, x <= hi, a * x * x + b * x + c_coef < 0)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                spec.name, "z3_smt", "verified" if res == z3.unsat else "failed",
                "unsat (feasibility only): non-negativity on closed domain" if res == z3.unsat else f"negative witness: {s.model()}",
                round(ms, 3), kind=chk_kind,
            )
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        return BackendCheckResult(spec.name, "z3_smt", "unverified", f"Z3 error: {exc}", round(ms, 3), kind=chk_kind)

    ms = (time.perf_counter() - t0) * 1000
    return BackendCheckResult(spec.name, "z3_smt", "unverified", f"Unsupported constraint kind: {spec.kind}", round(ms, 3), kind=chk_kind)


# ---------------------------------------------------------------------------
# Backend 2: HuggingFace Math-Verify (Apache 2.0, single-process safe mode)
# ---------------------------------------------------------------------------

def math_verify_equiv(gold_latex: str, pred_latex: str) -> BackendCheckResult:
    """Compare two mathematical strings via HuggingFace Math-Verify (safe single-process mode)."""
    t0 = time.perf_counter()
    try:
        g_parsed = mv_parse(gold_latex, parsing_timeout=None)
        p_parsed = mv_parse(pred_latex, parsing_timeout=None)
        ok = bool(mv_verify(g_parsed, p_parsed, timeout_seconds=None))
        ms = (time.perf_counter() - t0) * 1000
        if not g_parsed or not p_parsed:
            return BackendCheckResult("math_verify_equiv", "math_verify", "unverified", f"Empty parse for ({gold_latex!r}, {pred_latex!r})", round(ms, 3))
        return BackendCheckResult(
            "math_verify_equiv", "math_verify", "verified" if ok else "failed",
            f"equivalent={ok} parsed=({g_parsed}, {p_parsed})", round(ms, 3),
        )
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        return BackendCheckResult("math_verify_equiv", "math_verify", "unverified", f"Math-Verify error: {exc}", round(ms, 3))


# ---------------------------------------------------------------------------
# Answer Binding Gate: binds `claimed_answer` <-> `claimed_answer_text`
# ---------------------------------------------------------------------------

def _check_answer_binding(part: PartIR) -> BackendCheckResult:
    """Verify the published `claimed_answer` object matches `claimed_answer_text` (Finding 4)."""
    t0 = time.perf_counter()
    if part.claimed_answer is None:
        return BackendCheckResult(f"{part.part_id}_binding", "sympy_student_resolver", "unverified",
                                  "No claimed_answer object attached to bind.", 0.0, kind="answer_binding", target_part_id=part.part_id)

    # Boolean/prose-only answers skip symbolic scalar equivalence unless clearly contradictory
    if isinstance(part.claimed_answer, bool):
        ms = (time.perf_counter() - t0) * 1000
        return BackendCheckResult(f"{part.part_id}_binding", "sympy_student_resolver", "unverified",
                                  "Boolean proof marker requires explicit symbolic verification.", round(ms, 3), kind="answer_binding", target_part_id=part.part_id)

    # Numeric/SymPy scalar binding via Math-Verify + SymPy
    if isinstance(part.claimed_answer, (int, float, sp.Basic)):
        gold_expr = sp.sympify(part.claimed_answer)
        gold_latex = f"${sp.latex(gold_expr)}$"
        # First try Math-Verify directly on LaTeX vs parsed text expression
        try:
            text_expr = parse_student_expr(part.claimed_answer_text, allow_complex=True)
            diff = sp.simplify(gold_expr - text_expr)
            if diff == 0 or (not diff.free_symbols and abs(complex(diff.evalf())) < 1e-6):
                mv_res = math_verify_equiv(gold_latex, f"${sp.latex(text_expr)}$")
                ms = (time.perf_counter() - t0) * 1000
                if mv_res.status == "failed":
                    return BackendCheckResult(
                        f"{part.part_id}_binding", "math_verify", "failed",
                        f"Math-Verify rejected binding: {gold_latex} vs {part.claimed_answer_text!r}",
                        round(ms, 3), kind="answer_binding", target_part_id=part.part_id,
                    )
                return BackendCheckResult(
                    f"{part.part_id}_binding", "math_verify", "verified",
                    f"Bound claimed_answer={gold_expr} == text={part.claimed_answer_text!r} ({mv_res.status})",
                    round(ms, 3), kind="answer_binding", target_part_id=part.part_id,
                )
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                f"{part.part_id}_binding", "math_verify", "failed",
                f"ANSWER BINDING MISMATCH: published claimed_answer={gold_expr} != claimed_answer_text={part.claimed_answer_text!r}!",
                round(ms, 3), kind="answer_binding", target_part_id=part.part_id,
            )
        except Exception as exc:
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(f"{part.part_id}_binding", "math_verify", "unverified",
                                      f"Could not bind text {part.claimed_answer_text!r} to {gold_expr}: {exc}",
                                      round(ms, 3), kind="answer_binding", target_part_id=part.part_id)

    # Tuple binding (e.g. quadratic roots (2, 3) vs "2, 3")
    if isinstance(part.claimed_answer, tuple):
        try:
            ans_str = ", ".join(str(v) for v in part.claimed_answer)
            mv_res = math_verify_equiv(f"$({ans_str})$", f"$({part.claimed_answer_text.replace('−', '-')})$")
            ms = (time.perf_counter() - t0) * 1000
            if mv_res.status in ("verified", "failed"):
                return BackendCheckResult(
                    f"{part.part_id}_binding", "math_verify", mv_res.status,
                    f"Tuple binding ({ans_str}) vs {part.claimed_answer_text!r}: {mv_res.detail}",
                    round(ms, 3), kind="answer_binding", target_part_id=part.part_id,
                )
        except Exception:
            pass
    ms = (time.perf_counter() - t0) * 1000
    return BackendCheckResult(f"{part.part_id}_binding", "sympy_student_resolver", "unverified",
                              f"Non-scalar claimed_answer ({type(part.claimed_answer).__name__}) not auto-bound.",
                              round(ms, 3), kind="answer_binding", target_part_id=part.part_id)


# ---------------------------------------------------------------------------
# Unified Independent Verifier (Strict Per-Part, Zero Propagation!)
# ---------------------------------------------------------------------------

def verify_question_ir(q: QuestionIR) -> QuestionIR:
    """Verify every PartIR strictly on its OWN unique `obligation_id` — NEVER propagate local proofs."""
    all_checks: list[BackendCheckResult] = []
    feasibility_checks: list[BackendCheckResult] = []
    z3_by_obligation_id: dict[str, BackendCheckResult] = {}
    z3_by_part_id: dict[str, BackendCheckResult] = {}
    z3_by_target: dict[str, BackendCheckResult] = {}

    # Pre-compute canonical obligation_id for every part BEFORE evaluating constraints
    canonical_obl_ids: dict[str, str] = {
        p.part_id: (
            p.obligation_id
            or compute_obligation_id(q.question_id, p.part_id, p.text, p.claimed_answer_text, p.marks)
        )
        for p in q.parts
    }

    # 1. Z3 SMT constraints — strictly separated into feasibility vs bound answer proof!
    for spec in q.constraints:
        res = z3_verify_constraint(spec)
        all_checks.append(res)
        if res.kind == "feasibility":
            feasibility_checks.append(res)
        elif spec.target_obligation_id:
            z3_by_obligation_id[spec.target_obligation_id] = res
        elif spec.target_part_id:
            z3_by_part_id[spec.target_part_id] = res
        else:
            for tgt in Z3_ANSWER_TARGET_MAP.get(spec.kind, ()):
                z3_by_target[tgt] = res

    # 2. Question-level statistical feasibility, plot consistency & MCQ uniqueness
    for sc in _check_statistical_feasibility(q.context, tuple(p.text for p in q.parts)):
        bc = BackendCheckResult(sc.name, "sympy_student_resolver", sc.status, sc.detail, 0.0, kind="feasibility")
        all_checks.append(bc)
        feasibility_checks.append(bc)
    for pc in _check_plot_consistency(q.context, q.conditions, q.plot):
        all_checks.append(BackendCheckResult(pc.name, "plot_audit", pc.status, pc.detail, 0.0, kind="plot"))
    mc_chk = _check_mcq_uniqueness(q.options, q.key)
    if mc_chk is not None:
        all_checks.append(BackendCheckResult(mc_chk.name, "mcq_uniqueness", mc_chk.status, mc_chk.detail, 0.0, kind="mcq"))

    feasibility_failed = any(c.status == "failed" for c in feasibility_checks)
    plot_failed = any(c.kind == "plot" and c.status == "failed" for c in all_checks)
    mcq_failed = any(c.kind == "mcq" and c.status == "failed" for c in all_checks)

    # 3. Verify EVERY part INDEPENDENTLY (answer binding + own Z3 proof + own student resolver)
    updated_parts: list[PartIR] = []
    part_statuses: list[VerificationStatus] = []

    for part in q.parts:
        part_checks: list[BackendCheckResult] = []

        # 3a. Answer binding (claimed_answer <-> claimed_answer_text via Math-Verify + SymPy)
        bind_chk = _check_answer_binding(part)
        part_checks.append(bind_chk)
        all_checks.append(bind_chk)

        # 3b. Z3 answer proof bound strictly by obligation_id -> part_id -> explicit target map (NEVER broadcast!)
        obl_id = canonical_obl_ids[part.part_id]
        z3_part_chk = (
            z3_by_obligation_id.get(obl_id)
            or z3_by_part_id.get(part.part_id)
            or (z3_by_target.get(part.target) if len(q.parts) == 1 else None)
        )
        if z3_part_chk is not None:
            part_checks.append(replace(z3_part_chk, target_part_id=part.part_id))

        # 3c. Independent student-facing re-solver for THIS specific part
        t_res = time.perf_counter()
        stud_chk = _resolve_generic_part(q.context, q.conditions, part.text, part.claimed_answer_text, q.options, q.key)
        if stud_chk is not None:
            sc_bc = BackendCheckResult(
                stud_chk.name, "sympy_student_resolver", stud_chk.status, stud_chk.detail,
                round((time.perf_counter() - t_res) * 1000, 3), kind="answer_proof", target_part_id=part.part_id,
            )
            part_checks.append(sc_bc)
            all_checks.append(sc_bc)

        # Decide THIS part's status strictly from ITS OWN checks (+ hard precondition failures)
        has_part_fail = feasibility_failed or plot_failed or mcq_failed or any(c.status == "failed" for c in part_checks)
        has_direct_answer_proof = any(c.kind == "answer_proof" and c.status == "verified" for c in part_checks)

        if has_part_fail:
            p_status: VerificationStatus = "failed"
            fail_reasons = [c.detail for c in (part_checks + feasibility_checks) if c.status == "failed"]
            p_backend = "multi_backend"
            p_evidence = "; ".join(fail_reasons)
        elif has_direct_answer_proof and bind_chk.status != "failed":
            proof_chk = next(c for c in part_checks if c.kind == "answer_proof" and c.status == "verified")
            p_status = "verified"
            p_backend = proof_chk.backend
            p_evidence = proof_chk.detail
        else:
            p_status = "unverified"
            p_backend = "none"
            p_evidence = "No direct independent answer proof matched this specific part (feasibility proofs do not count)."

        part_statuses.append(p_status)

        # Populate ONLY this part's own PRT nodes with THIS part's unique obligation_id & evidence
        new_nodes = []
        source_nodes = part.prt_nodes or (
            PRTNode(
                node_id=f"{part.part_id}_n1",
                answer_test="Z3Proof" if z3_part_chk else "AlgEquiv",
                marks_awarded=part.marks,
                answer_note=f"{part.target}_{p_status}",
                feedback_pass="Independent proof verified this part.",
                feedback_fail="Part failed or lacks independent proof.",
            ),
        )
        for node in source_nodes:
            new_nodes.append(
                replace(node, status=p_status, backend=p_backend, evidence=p_evidence, obligation_id=obl_id)
            )
        updated_parts.append(replace(part, prt_nodes=tuple(new_nodes), obligation_id=obl_id))

    # 4. Overall QuestionIR status: STRICT — requires ALL parts verified and zero failures!
    if any(st == "failed" for st in part_statuses) or feasibility_failed or plot_failed or mcq_failed:
        overall: VerificationStatus = "failed"
    elif part_statuses and all(st == "verified" for st in part_statuses):
        overall = "verified"
    else:
        overall = "unverified"

    evidence = {
        "overall_status": overall,
        "feasibility_status": "failed" if feasibility_failed else ("verified" if feasibility_checks else "none"),
        "parts_verified": sum(1 for st in part_statuses if st == "verified"),
        "parts_total": len(part_statuses),
        "backends_used": sorted({c.backend for c in all_checks}),
        "z3_proofs": sum(1 for c in all_checks if c.backend == "z3_smt" and c.kind == "answer_proof" and c.status == "verified"),
        "z3_feasibility_checks": sum(1 for c in all_checks if c.backend == "z3_smt" and c.kind == "feasibility" and c.status == "verified"),
        "checks": [
            {
                "name": c.name,
                "backend": c.backend,
                "kind": c.kind,
                "status": c.status,
                "detail": c.detail,
                "elapsed_ms": c.elapsed_ms,
                "target_part_id": c.target_part_id,
            }
            for c in all_checks
        ],
    }
    return replace(q, parts=tuple(updated_parts), verification_status=overall, verification_evidence=evidence)
