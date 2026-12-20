"""One isolated NEXUS mode per process. No ATHENA imports."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "engine/src"))


def blind(rows, commit):
    from mie.service.blind_coordinator import IsolatedBlindSolveCoordinator

    engine = IsolatedBlindSolveCoordinator(engine_mode="sapience", engine_commit=commit)
    results = []
    for row in rows:
        try:
            rec = engine.solve_one(row)
            if not engine.verify_frozen_record(rec):
                raise ValueError("prediction hash")
            results.append(rec.model_dump(mode="json"))
        except (
            ValueError,
            RuntimeError,
            KeyError,
            TypeError,
            ArithmeticError,
            IndexError,
            OSError,
            AssertionError,
            ImportError,
            subprocess.SubprocessError,
        ) as e:
            results.append({"problem_id": row["problem_id"], "error": type(e).__name__})
    return results


def author(mode, data):
    from dataclasses import asdict

    import sympy as s
    from mie.service.contract_v1 import ConstraintInput
    from mie.service.math_executor import MathTaskSpec
    from mie.service.math_service_v1 import check_feasibility
    from mie.service.math_service_v1 import verify_structured_task as verify
    from mie.service.safe_cas import VerifiedQuestionRegistry

    x = s.Symbol("x", real=True)

    def task(op, answer, expr=None, domain=None, options=(), key=None, **params):
        return MathTaskSpec(
            "negative",
            "a",
            1,
            1,
            op,
            expr,
            x,
            domain,
            params,
            answer,
            str(answer),
            options,
            key,
        )

    if mode == "features":
        from mie.synthesis.titan_priors import extract_student_features

        return [extract_student_features(**q) for q in data]
    if mode == "risk":
        cases = [
            task("pdf_normalize", 999, 2 * x, (0, 1)),
            task("ode_check", 999, s.exp(x), coeff=1),
            task("binomial_prob", 4, n=2, k=2, p=2),
            task("solve_equation", [0, s.pi], s.sin(x)),
            task("pdf_mean", 1, s.Integer(2), (0, 1)),
            task("evaluate", 1, x, at=1, options=(1, 1, 2, 3, 4)),
            task("period_amplitude", (-s.pi, 1), freq=-2, amp=1),
            task("solve_equation", [-1, 1, 2], x * x - 1, (-3, 3)),
            task("solve_equation", [1], x * x - 1, (-3, 3)),
            task(
                "evaluate", 1, x, at=1, options=(1, 2, 3, 4, s.Rational(3, 3)), key="A"
            ),
            task("evaluate", 7, x, at=2),
            task("pdf_normalize", 23, 3 * x * x, (0, 1)),
            task("binomial_prob", -1, n=1, k=1, p=-1),
        ]
        return [asdict(verify(t, registry=VerifiedQuestionRegistry())) for t in cases]
    if mode == "feasible":
        return [
            a.model_dump(mode="json")
            for a in check_feasibility(
                [
                    ConstraintInput(name="sample", kind="int_sample_count", params=p)
                    for p in data
                ]
            )
        ]

    def read(node, depth=0):
        if depth > 10:
            raise ValueError("depth")
        if type(node) is int and abs(node) < 10**9:
            return s.Integer(node)
        if node == "x":
            return x
        if node == "pi":
            return s.pi
        if type(node) is list and len(node) == 3:
            op, a, b = node
            a, b = read(a, depth + 1), read(b, depth + 1)
            if op == "add":
                return a + b
            if op == "mul":
                return a * b
            if op == "div" and b.is_Integer and b != 0:
                return a / b
            if op == "pow" and b.is_Integer and 0 <= b <= 6 and node[1] == "x":
                return x**b
        raise ValueError("unsupported expression")

    if mode != "structured":
        raise ValueError("mode")
    out = []
    for row in data:
        op = row["op"]
        if op not in (
            "evaluate",
            "tangent_gradient",
            "average_value",
            "definite_integral",
            "binomial_prob",
            "indep_square_prob",
            "differentiate",
        ):
            raise ValueError("op")
        params = {k: read(v) for k, v in row["params"].items()}
        if op == "binomial_prob" and not (
            0 <= params["p"] <= 1
            and 0 <= params["k"] <= params["n"] <= 20
            and params["n"].is_Integer
            and params["k"].is_Integer
        ):
            raise ValueError("distribution")
        if op == "indep_square_prob" and not 0 <= params["prob"] <= 1:
            raise ValueError("probability")
        opts = tuple(map(read, row["options"]))
        key = row["key"]
        if len(opts) != 5 or key not in list("ABCDE") or len(set(opts)) != 5:
            raise ValueError("choices")
        spec = MathTaskSpec(
            row["id"],
            "a",
            1,
            1,
            op,
            read(row["expr"]),
            x,
            None,
            params,
            read(row["answer"]),
            "",
            opts,
            key,
        )
        out.append(asdict(verify(spec, registry=VerifiedQuestionRegistry())))
    return out


if __name__ == "__main__":
    mode, commit = sys.argv[1:]
    data = json.load(sys.stdin)
    print(json.dumps(blind(data, commit) if mode == "blind" else author(mode, data)))
