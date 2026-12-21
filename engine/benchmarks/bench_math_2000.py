"""2,000+ Independent Mathematical Verification, Domain-Trap, Edge-Case & Security Benchmark."""

from __future__ import annotations

import json
import statistics
import time

from mie.data.schemas import FigureCurve, FigurePoint, FigureSpec, VerificationEpistemicStatus
from mie.math_engine import (
    MathVerificationEngine,
    SandboxedMathVerifier,
    UnsafeMathInputError,
    parse_math_expression,
)


def build_2000_cases() -> list[dict]:
    cases: list[dict] = []

    # 1. Algebraic, Log, Exp & Trig Equivalence + Domain Traps (620 cases)
    for k in range(1, 32):  # 31 * 20 = 620
        a = (k % 7) + 1
        b = ((k + 2) % 5) + 1
        r = a + b
        s = a * b
        items = [
            ("equiv", f"(x+{a})^2", f"x^2 + {2 * a}*x + {a * a}", True),
            ("equiv", f"(x-{a})*(x+{b})", f"x^2 + ({b - a})*x - {a * b}", True),
            ("equiv", rf"\frac{{x^2 - {a * a}}}{{x + {a}}}", f"x - {a}", False),  # Removable discontinuity at x = -a
            ("equiv", rf"\ln(x^{2 * b})", rf"{2 * b}\ln(x)", False),  # Domain trap x < 0
            ("equiv", rf"\ln(e^({a}*x))", f"{a}*x", True),
            ("equiv", r"\sqrt{x^2}", "x", False),  # Sign trap x < 0
            ("equiv", r"\sqrt{x^2}", "|x|", True),
            ("equiv", f"log({a}*x*y)", f"log({a}*x) + log(y)", False),  # Negative domain trap
            ("equiv", f"1/(x-{a}) + 1/(x+{a})", f"2*x/(x^2 - {a * a})", True),
            ("equiv", f"cos(2*x) + {a}", f"1 - 2*sin(x)^2 + {a}", True),
            ("equiv", f"{a}*sin(x)^2 + {a}*cos(x)^2", f"{a}", True),
            ("equiv", f"tan(x) + {a}", f"sin(x)/cos(x) + {a}", True),
            ("equiv", f"exp({a}*x)*exp({b}*x)", f"exp({r}*x)", True),
            ("equiv", f"e^({a}*x) + {b}", f"(e^x)^{a} + {b}", True),
            ("equiv", f"x^3 - {a**3}", f"(x-{a})*(x^2 + {a}*x + {a * a})", True),
            ("equiv", f"(x+{a})^2", f"x^2 + {a * a}", False),  # Classic freshman's dream error
            ("equiv", f"({a}*x - {s})/{a}", f"x - {b}", True),
            ("equiv", f"x^2 + {2 * a}*x + {a * a + b}", f"(x+{a})^2 + {b}", True),
            ("equiv", rf"\frac{{1}}{{\sqrt{{{a + 1}}}}}", rf"\frac{{\sqrt{{{a + 1}}}}}{{{a + 1}}}", True),
            ("equiv", f"{a}*sin(x) + {b}*cos(x)", f"{a}*sin(x) - {b}*cos(x)", False),
        ]
        for idx_i, (kind, expr_a, expr_b, exp) in enumerate(items):
            cases.append({"kind": kind, "id": f"alg-{k}-{idx_i}", "a": expr_a, "b": expr_b, "expected": exp})

    # 2. Calculus Derivatives (320 cases)
    for k in range(1, 33):  # 32 * 10 = 320
        a = (k % 6) + 2
        b = (k % 5) + 1
        d_items = [
            (f"{a}*x^3 - {b}*x^2 + {a}", f"{3 * a}*x^2 - {2 * b}*x", True),
            (f"{a}*x^3 - {b}*x", f"{3 * a}*x^2", False),
            (f"sin({a}*x + {b})", f"{a}*cos({a}*x + {b})", True),
            (f"cos({a}*x)", f"{a}*sin({a}*x)", False),  # Missing negative sign
            (f"e^({a}*x)", f"{a}*e^({a}*x)", True),
            (f"e^({a}*x)", f"e^({a}*x)", False),
            (f"log({a}*x + {b})", f"{a}/({a}*x + {b})", True),
            (f"x*exp({a}*x)", f"({a}*x + 1)*exp({a}*x)", True),
            (f"(x^2 + {b})^{a}", f"{2 * a}*x*(x^2 + {b})^{a - 1}", True),
            (f"{b}*cos(x^2)", f"-{2 * b}*x*sin(x^2)", True),
        ]
        for idx_i, (f, df, exp) in enumerate(d_items):
            cases.append({"kind": "deriv", "id": f"drv-{k}-{idx_i}", "f": f, "df": df, "expected": exp})

    # 3. Definite Integrals (240 cases)
    for k in range(1, 31):  # 30 * 8 = 240
        a = (k % 5) + 1
        b = a + 1
        c = (k % 4) + 2
        i_items = [
            (f"{2 * c}*x", "0", f"{a}", f"{c * a * a}", True),
            ("3*x^2", "0", f"{a}", f"{a**3}", True),
            ("3*x^2", "0", f"{a}", f"{a**3 + 1}", False),
            (f"{c}*e^x", "0", "1", f"{c}*(e - 1)", True),
            (f"{c}/x", "1", "e", f"{c}", True),
            (f"{c}*sin(x)", "0", "pi", f"{2 * c}", True),
            (f"{c}*cos(x)", "0", "pi/2", "0", False),
            (f"{c}*x*(x + 1)", "0", "1", f"5*{c}/6", True),
        ]
        for idx_i, (f, lo, hi, cand, exp) in enumerate(i_items):
            cases.append({"kind": "int", "id": f"int-{k}-{idx_i}", "f": f, "lo": lo, "hi": hi, "cand": cand, "expected": exp})

    # 4. Equations & Inequalities / Solution Sets (260 cases)
    for k in range(1, 27):  # 26 * 10 = 260
        r1 = (k % 5) + 1
        r2 = r1 + ((k + 1) % 4) + 1
        s_items = [
            (f"(x - {r1})*(x - {r2}) = 0", rf"\{{{r1}, {r2}\}}", None, True),
            (f"(x - {r1})*(x - {r2}) = 0", rf"\{{{r1}\}}", None, False),
            (f"x^2 - {r1 * r1} <= 0", f"[-{r1}, {r1}]", None, True),
            (f"x^2 - {r1 * r1} < 0", f"[-{r1}, {r1}]", None, False),  # Endpoint inclusion trap
            (f"{r1}*x - {r1 * r2} > 0", f"({r2}, oo)", None, True),
            (f"e^({r1}*x) - 1 = 0", r"\{0\}", None, True),
            (f"log(x) = {r1}", rf"\{{e^{r1}\}}", None, True),
            (f"x^2 + {r1} = 0", rf"\{{-{r1}, {r1}\}}", None, False),
            ("sin(x) = 1/2", r"\{\frac{\pi}{6}, \frac{5\pi}{6}\}", "[0, 2*pi]", True),
            ("cos(x) = 0", r"\{\frac{\pi}{2}\}", "[0, 2*pi]", False),
        ]
        for idx_i, (eq, cand, dom, exp) in enumerate(s_items):
            cases.append({"kind": "sol", "id": f"sol-{k}-{idx_i}", "eq": eq, "cand": cand, "dom": dom, "expected": exp})

    # 5. Linear Systems (160 cases)
    for k in range(1, 81):  # 80 * 2 = 160
        x0 = (k % 7) - 3
        y0 = ((k * 3) % 7) - 2
        c1 = 2 * x0 + y0
        c2 = x0 - 3 * y0
        cases.append({"kind": "linsys", "id": f"sys-t-{k}", "eqs": [f"2*x + y = {c1}", f"x - 3*y = {c2}"], "vars": ["x", "y"], "cand": [f"{x0}", f"{y0}"], "expected": True})
        cases.append({"kind": "linsys", "id": f"sys-f-{k}", "eqs": [f"2*x + y = {c1}", f"x - 3*y = {c2}"], "vars": ["x", "y"], "cand": [f"{x0 + 1}", f"{y0}"], "expected": False})

    # 6. Piecewise Continuity & Differentiability (140 cases)
    for k in range(1, 36):  # 35 * 4 = 140
        m = (k % 5) + 1
        c = m * m - 2 * m
        cases.append({"kind": "pw", "id": f"pw-c-{k}", "pw": rf"\begin{{cases}} x^2 & x < {m} \\ {m}^2 & x \ge {m} \end{{cases}}", "pt": f"{m}", "diff": False, "expected": True})
        cases.append({"kind": "pw", "id": f"pw-d-{k}", "pw": rf"\begin{{cases}} x^2 & x < {m} \\ {m}^2 + 1 & x \ge {m} \end{{cases}}", "pt": f"{m}", "diff": False, "expected": False})
        cases.append({"kind": "pw", "id": f"pw-nd-{k}", "pw": rf"\begin{{cases}} {m}*x & x < 0 \\ 0 & x \ge 0 \end{{cases}}", "pt": "0", "diff": True, "expected": False})
        cases.append({"kind": "pw", "id": f"pw-sm-{k}", "pw": rf"\begin{{cases}} x^2 & x < {m} \\ {2 * m}*x - {m * m} & x \ge {m} \end{{cases}}", "pt": f"{m}", "diff": True, "expected": True})

    # 7. Transition Matrices & Financial Recurrences (160 cases)
    for k in range(1, 41):  # 40 * 4 = 160
        u0 = 100.0 * ((k % 5) + 1)
        r = 1.0 + 0.01 * ((k % 4) + 2)
        d = 10.0 * (k % 3)
        u2 = r * (r * u0 + d) + d
        cases.append({"kind": "markov", "id": f"mkv-t-{k}", "mat": r"\begin{bmatrix} 0.8 & 0.2 \\ 0.2 & 0.8 \end{bmatrix}", "vec": r"\begin{bmatrix} 0.5 \\ 0.5 \end{bmatrix}", "expected": True})
        cases.append({"kind": "markov", "id": f"mkv-f-{k}", "mat": r"\begin{bmatrix} 0.8 & 0.2 \\ 0.2 & 0.8 \end{bmatrix}", "vec": r"\begin{bmatrix} 0.6 \\ 0.4 \end{bmatrix}", "expected": False})
        cases.append({"kind": "rec", "id": f"rec-t-{k}", "u0": u0, "r": r, "d": d, "n": 2, "cand": u2, "expected": True})
        cases.append({"kind": "rec", "id": f"rec-f-{k}", "u0": u0, "r": r, "d": d, "n": 2, "cand": u2 + 5.0, "expected": False})

    # 8. Probability (Binomial & Normal, 140 cases)
    for k in range(1, 36):  # 35 * 4 = 140
        p = 0.25 if k % 2 == 0 else 0.5
        n = 4
        # Sum k=0..4 == 1.0 exactly
        cases.append({"kind": "bin", "id": f"bin-all-{k}", "n": n, "p": p, "kmin": 0, "kmax": n, "cand": 1.0, "expected": True})
        cases.append({"kind": "bin", "id": f"bin-bad-{k}", "n": n, "p": p, "kmin": 0, "kmax": n, "cand": 0.9, "expected": False})
        mu = float(k)
        cases.append({"kind": "norm", "id": f"nrm-sym-{k}", "mu": mu, "sd": 2.0, "lo": None, "hi": mu, "cand": 0.5, "expected": True})
        cases.append({"kind": "norm", "id": f"nrm-bad-{k}", "mu": mu, "sd": 2.0, "lo": None, "hi": mu, "cand": 0.75, "expected": False})

    # 9. Figure Consistency & Anti-Leak (60 cases)
    for k in range(1, 21):  # 20 * 3 = 60
        cases.append(
            {
                "kind": "fig",
                "id": f"fig-ok-{k}",
                "fig": FigureSpec(x_min=-2, x_max=5, y_min=-2, y_max=30, functions=[FigureCurve(expr=f"{k}*x^2")]),
                "ans": ["10"],
                "expected": True,
            }
        )
        cases.append(
            {
                "kind": "fig",
                "id": f"fig-leak-{k}",
                "fig": FigureSpec(x_min=-2, x_max=5, y_min=-2, y_max=10, points=[FigurePoint(x=2, y=4, label=f"P(2,{k})")]),
                "ans": ["(2,4)"],
                "expected": False,
            }
        )
        cases.append(
            {
                "kind": "fig",
                "id": f"fig-off-{k}",
                "fig": FigureSpec(x_min=0, x_max=2, y_min=-5, y_max=-1, functions=[FigureCurve(expr=f"x^2 + {k + 10}")]),
                "ans": ["0"],
                "expected": False,
            }
        )

    return cases


def run_adversarial_security_checks() -> dict:
    payloads = [
        "__import__('os').system('echo pwned')",
        "x.__class__.__bases__[0].__subclasses__()",
        "eval('1+1')",
        "exec('import sys')",
        "(lambda y: y)(x)",
        r"\def\foo{x+1}",
        r"\input{/etc/passwd}",
        "9**9**9",
        "x**500",
        "factorial(500)",
        "x; os.system('ls')",
        "x' + str(1)",
        "sin(sin(sin(sin(sin(sin(sin(sin(sin(x)))))))))",  # depth 9 > MAX_CALL_DEPTH=8
        "a" * 5000,
    ]
    blocked = 0
    for p in payloads:
        try:
            res = parse_math_expression(p)
            if not res.parse_ok:
                blocked += 1
        except UnsafeMathInputError:
            blocked += 1

    with SandboxedMathVerifier(timeout_sec=1.5) as sb:
        r_ok = sb.verify_equivalence("tan(x)", "sin(x)/cos(x)")
        r_trap = sb.verify_equivalence(r"\ln(x^2)", r"2\ln(x)")
        r_to = sb.verify_equivalence("sum_expr", "1", timeout_sec=0.0001)
    return {
        "adversarial_total": len(payloads),
        "adversarial_blocked": blocked,
        "sandbox_equiv_status": r_ok.status.value,
        "sandbox_trap_status": r_trap.status.value,
        "sandbox_forced_timeout_status": r_to.status.value,
        "sandbox_timeouts_recovered": sb.timeout_count,
    }


def main() -> None:
    engine = MathVerificationEngine()
    cases = build_2000_cases()
    latencies: list[float] = []
    correct = 0
    fp = 0
    fn = 0
    unverifiable = 0

    for c in cases:
        t0 = time.perf_counter()
        k = c["kind"]
        if k == "equiv":
            res = engine.verify_equivalence(c["a"], c["b"])
        elif k == "deriv":
            res = engine.verify_derivative(c["f"], c["df"])
        elif k == "int":
            res = engine.verify_definite_integral(c["f"], c["lo"], c["hi"], c["cand"])
        elif k == "sol":
            res = engine.verify_solution_set(c["eq"], c["cand"], domain_raw=c["dom"])
        elif k == "linsys":
            res = engine.verify_linear_system(c["eqs"], c["vars"], c["cand"])
        elif k == "pw":
            res = engine.verify_piecewise_continuity(c["pw"], c["pt"], check_differentiable=c["diff"])
        elif k == "markov":
            res = engine.verify_transition_steady_state(c["mat"], c["vec"])
        elif k == "rec":
            res = engine.verify_recurrence_term(c["u0"], c["r"], c["d"], c["n"], c["cand"])
        elif k == "bin":
            res = engine.verify_binomial_probability(c["n"], c["p"], c["kmin"], c["kmax"], c["cand"])
        elif k == "norm":
            res = engine.verify_normal_probability(c["mu"], c["sd"], c["lo"], c["hi"], c["cand"])
        else:
            res = engine.verify_figure_consistency(c["fig"], c["ans"])
        latencies.append((time.perf_counter() - t0) * 1000.0)

        if res.status in (
            VerificationEpistemicStatus.UNVERIFIABLE,
            VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
        ):
            unverifiable += 1
        elif res.status == VerificationEpistemicStatus.PROVED_CORRECT:
            if c["expected"]:
                correct += 1
            else:
                fp += 1
        elif res.status == VerificationEpistemicStatus.PROVED_INCORRECT:
            if not c["expected"]:
                correct += 1
            else:
                fn += 1

    lats = sorted(latencies)
    verified = len(cases) - unverifiable
    adv = run_adversarial_security_checks()
    summary = {
        "total_cases": len(cases),
        "verified_cases": verified,
        "verification_coverage": round(verified / len(cases), 4),
        "unverifiable_cases": unverifiable,
        "unverifiable_rate": round(unverifiable / len(cases), 4),
        "accuracy_on_verified": round(correct / max(1, verified), 6),
        "overall_accuracy": round(correct / len(cases), 6),
        "false_positives": fp,
        "false_negatives": fn,
        "latency_ms": {
            "p50": round(statistics.median(lats), 2),
            "p95": round(lats[int(0.95 * len(lats)) - 1], 2),
            "p99": round(lats[int(0.99 * len(lats)) - 1], 2),
            "max": round(max(lats), 2),
        },
        "security_and_sandbox": adv,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
