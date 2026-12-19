"""Multi-Backend Independent Verification Engine (Z3 SMT + Math-Verify + Student Resolver).

Combines:
1. Z3 Theorem Prover (`z3-solver 5.5.0.0`, MIT): Formal SMT satisfiability & refutation proofs.
2. HuggingFace `Math-Verify 0.9.0` (Apache-2.0): Independent LaTeX/symbolic equivalence checker.
3. Independent Student-Facing Resolver (`mie.synthesis.student_verifier`): Stem/plot/MCQ audit.

Never reads generator self-flags. Always starts from `unverified` and promotes to `verified`
only when independent backend checks pass with zero failures.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

import z3
from math_verify import parse as mv_parse
from math_verify import verify as mv_verify

from mie.convergence.ir import ConstraintSpec, PRTNode, QuestionIR, VerificationStatus
from mie.synthesis.student_verifier import verify_student_question


@dataclass(frozen=True)
class BackendCheckResult:
    name: str
    backend: str
    status: VerificationStatus
    detail: str
    elapsed_ms: float


# ---------------------------------------------------------------------------
# Backend 1: Z3 SMT Formal Proofs (MIT License)
# ---------------------------------------------------------------------------

def z3_verify_constraint(spec: ConstraintSpec) -> BackendCheckResult:
    """Formally verify a declarative ConstraintSpec using Z3 SMT satisfiability / refutation."""
    t0 = time.perf_counter()
    p = spec.params
    s = z3.Solver()
    s.set("timeout", 2000)

    try:
        if spec.kind == "int_sample_count":
            n_val = int(p["n"])
            p_num = int(p["p_num"])
            p_den = int(p["p_den"])
            n, c = z3.Ints("n c")
            s.add(n == n_val, n > 0, c >= 0, c <= n, p_den * c == p_num * n)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.sat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", f"sat: {s.model()}", round(ms, 3))
            return BackendCheckResult(
                spec.name, "z3_smt", "failed",
                f"unsat: n={n_val}, p={p_num}/{p_den} has NO integer count c in [0, n]", round(ms, 3)
            )

        if spec.kind == "fencing_inequality":
            # Prove: ∀x ∈ ℝ, x*(L - 2x) >= A_thresh ⇔ c_lo <= x <= c_hi
            L = z3.Q(int(p["L_num"]), int(p.get("L_den", 1)))
            A = z3.Q(int(p["A_num"]), int(p.get("A_den", 1)))
            lo = z3.Q(int(p["lo_num"]), int(p.get("lo_den", 1)))
            hi = z3.Q(int(p["hi_num"]), int(p.get("hi_den", 1)))
            x = z3.Real("x")
            lhs = x * (L - 2 * x) >= A
            rhs = z3.And(x >= lo, x <= hi)
            # Refutation: check if symmetric difference (lhs != rhs) is satisfiable
            s.add(lhs != rhs)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat(lhs != rhs): formally proved exact equivalence", round(ms, 3))
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample found: {s.model()}", round(ms, 3))

        if spec.kind == "quadratic_roots":
            # Prove: ∀x ∈ ℝ, a*x^2 + b*x + c == 0 ⇔ (x == r1 ∨ x == r2)
            a, b, c_coef = z3.IntVal(int(p["a"])), z3.IntVal(int(p["b"])), z3.IntVal(int(p["c"]))
            r1 = z3.Q(int(p["r1_num"]), int(p.get("r1_den", 1)))
            r2 = z3.Q(int(p["r2_num"]), int(p.get("r2_den", 1)))
            x = z3.Real("x")
            s.add((a * x * x + b * x + c_coef == 0) != z3.Or(x == r1, x == r2))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: quadratic root set formally complete", round(ms, 3))
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample: {s.model()}", round(ms, 3))

        if spec.kind == "linear_solution":
            # Prove: ∀x ∈ ℝ, m*x + b == rhs ⇔ x == r
            m = z3.Q(int(p["m_num"]), int(p.get("m_den", 1)))
            b = z3.Q(int(p["b_num"]), int(p.get("b_den", 1)))
            rhs = z3.Q(int(p["rhs_num"]), int(p.get("rhs_den", 1)))
            r = z3.Q(int(p["r_num"]), int(p.get("r_den", 1)))
            x = z3.Real("x")
            s.add((m * x + b == rhs) != (x == r))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: unique linear root formally proved", round(ms, 3))
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"counterexample: {s.model()}", round(ms, 3))

        if spec.kind == "linear_system_coincident":
            a1, b1, c1 = z3.IntVal(int(p["a1"])), z3.IntVal(int(p["b1"])), z3.IntVal(int(p["c1"]))
            a2, b2, c2 = z3.IntVal(int(p["a2"])), z3.IntVal(int(p["b2"])), z3.IntVal(int(p["c2"]))
            x, y = z3.Reals("x y")
            s.add((a1 * x + b1 * y == c1) != (a2 * x + b2 * y == c2))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            if res == z3.unsat:
                return BackendCheckResult(spec.name, "z3_smt", "verified", "unsat: solution sets identical (infinitely many solutions)", round(ms, 3))
            return BackendCheckResult(spec.name, "z3_smt", "failed", f"non-coincident witness: {s.model()}", round(ms, 3))

        if spec.kind == "pythagorean_triple":
            a, b, c_val = int(p["a"]), int(p["b"]), int(p["c"])
            s.add(z3.IntVal(a) > 0, z3.IntVal(b) > 0, z3.IntVal(c_val) > 0,
                  z3.IntVal(a) * a + z3.IntVal(b) * b == z3.IntVal(c_val) * c_val)
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                spec.name, "z3_smt", "verified" if res == z3.sat else "failed",
                f"sat: {a}²+{b}²={c_val}²" if res == z3.sat else f"unsat: {a}²+{b}² != {c_val}²",
                round(ms, 3),
            )

        if spec.kind == "vector_dot":
            u1, u2, v1, v2, claimed = (int(p[k]) for k in ("u1", "u2", "v1", "v2", "claimed"))
            s.add(z3.IntVal(u1) * v1 + z3.IntVal(u2) * v2 == z3.IntVal(claimed))
            res = s.check()
            ms = (time.perf_counter() - t0) * 1000
            return BackendCheckResult(
                spec.name, "z3_smt", "verified" if res == z3.sat else "failed",
                f"sat: u·v={claimed}" if res == z3.sat else f"unsat: u·v != {claimed}",
                round(ms, 3),
            )

        if spec.kind == "domain_nonneg":
            # Verify polynomial a*x^2 + b*x + c >= 0 on [lo, hi]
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
                "unsat: non-negativity formally proved on closed domain" if res == z3.unsat else f"negative witness: {s.model()}",
                round(ms, 3),
            )

    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        return BackendCheckResult(spec.name, "z3_smt", "unverified", f"Z3 error: {exc}", round(ms, 3))

    ms = (time.perf_counter() - t0) * 1000
    return BackendCheckResult(spec.name, "z3_smt", "unverified", f"Unsupported constraint kind: {spec.kind}", round(ms, 3))


# ---------------------------------------------------------------------------
# Backend 2: HuggingFace Math-Verify (Apache 2.0, single-process safe mode)
# ---------------------------------------------------------------------------

def math_verify_equiv(gold_latex: str, pred_latex: str) -> BackendCheckResult:
    """Compare two mathematical strings via HuggingFace Math-Verify without Windows spawn errors."""
    t0 = time.perf_counter()
    try:
        # Passing parsing_timeout=None / timeout_seconds=None avoids WinError 6 spawn crashes
        g_parsed = mv_parse(gold_latex, parsing_timeout=None)
        p_parsed = mv_parse(pred_latex, parsing_timeout=None)
        ok = bool(mv_verify(g_parsed, p_parsed, timeout_seconds=None))
        ms = (time.perf_counter() - t0) * 1000
        if not g_parsed or not p_parsed:
            return BackendCheckResult("math_verify_equiv", "math_verify", "unverified", f"Empty parse for ({gold_latex!r}, {pred_latex!r})", round(ms, 3))
        return BackendCheckResult(
            "math_verify_equiv", "math_verify", "verified" if ok else "failed",
            f"equivalent={ok} parsed=({g_parsed}, {p_parsed})", round(ms, 3)
        )
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        return BackendCheckResult("math_verify_equiv", "math_verify", "unverified", f"Math-Verify error: {exc}", round(ms, 3))


# ---------------------------------------------------------------------------
# Unified Independent Verifier (Z3 + Math-Verify + Student-Facing Resolver)
# ---------------------------------------------------------------------------

def verify_question_ir(q: QuestionIR) -> QuestionIR:
    """Independently verify a QuestionIR across all applicable backends and populate PRT nodes."""
    checks: list[BackendCheckResult] = []

    # 1. Z3 SMT formal constraint proofs
    for spec in q.constraints:
        checks.append(z3_verify_constraint(spec))

    # 2. Independent student-facing text/plot/MCQ audit
    t0 = time.perf_counter()
    stud_audit = verify_student_question(
        question_id=q.question_id,
        context=q.context,
        conditions=q.conditions,
        part_texts=tuple(p.text for p in q.parts),
        answer_texts=tuple(p.claimed_answer_text for p in q.parts),
        options=q.options,
        key=q.key,
        plot=q.plot,
    )
    stud_ms = (time.perf_counter() - t0) * 1000
    for sc in stud_audit.checks:
        checks.append(BackendCheckResult(sc.name, "sympy_student_resolver", sc.status, sc.detail, round(stud_ms / max(1, len(stud_audit.checks)), 3)))

    # 3. Populate per-part PRT nodes with REAL backend evidence
    updated_parts = []
    has_failure = any(c.status == "failed" for c in checks)
    z3_passed = [c for c in checks if c.backend == "z3_smt" and c.status == "verified"]
    stud_passed = [c for c in checks if c.backend == "sympy_student_resolver" and c.status == "verified"]
    for part in q.parts:
        prt_nodes = []
        if part.prt_nodes:
            for node in part.prt_nodes:
                if has_failure:
                    st: VerificationStatus = "failed"
                    be = "multi_backend"
                    ev = "; ".join(c.detail for c in checks if c.status == "failed")
                elif z3_passed:
                    st = "verified"
                    be = "z3_smt"
                    ev = z3_passed[0].detail
                elif stud_passed:
                    st = "verified"
                    be = "sympy_student_resolver"
                    ev = stud_passed[0].detail
                else:
                    st = "unverified"
                    be = "none"
                    ev = "No independent backend proved this node."
                prt_nodes.append(replace(node, status=st, backend=be, evidence=ev))
        else:
            st = "failed" if has_failure else ("verified" if (z3_passed or stud_passed) else "unverified")
            be = "z3_smt" if z3_passed else ("sympy_student_resolver" if stud_passed else "none")
            ev = (z3_passed[0].detail if z3_passed else (stud_passed[0].detail if stud_passed else "No independent check matched."))
            prt_nodes.append(
                PRTNode(
                    node_id=f"{part.part_id}_n1",
                    answer_test="Z3Proof" if z3_passed else "AlgEquiv",
                    marks_awarded=part.marks,
                    answer_note=f"{part.target}_{st}",
                    feedback_pass="Independent verification passed.",
                    feedback_fail="Independent verification failed or abstained.",
                    status=st,
                    backend=be,
                    evidence=ev,
                )
            )
        updated_parts.append(replace(part, prt_nodes=tuple(prt_nodes)))

    if has_failure:
        overall: VerificationStatus = "failed"
    elif z3_passed or stud_audit.overall_status == "verified":
        overall = "verified"
    else:
        overall = "unverified"

    evidence = {
        "overall_status": overall,
        "backends_used": sorted({c.backend for c in checks}),
        "z3_proofs": sum(1 for c in checks if c.backend == "z3_smt" and c.status == "verified"),
        "checks": [
            {"name": c.name, "backend": c.backend, "status": c.status, "detail": c.detail, "elapsed_ms": c.elapsed_ms}
            for c in checks
        ],
    }
    return replace(q, parts=tuple(updated_parts), verification_status=overall, verification_evidence=evidence)
