"""One isolated NEXUS mode per process. No ATHENA imports."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "engine/src"))


def packet(payload, commit):
    # Only full student PDF bytes reach this interpreter. No filenames, version IDs, or teacher data.
    from base64 import b64decode
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location(
        "student_reader", Path(__file__).with_name("readback.py")
    )
    reader = module_from_spec(spec)
    spec.loader.exec_module(reader)
    requests = {}
    for encoded in payload:
        requests.update(reader.extract(b64decode(encoded, validate=True)))
    return [requests, blind(list(requests.values()), commit)]


def blind(rows, commit):
    from mie.service.blind_coordinator import IsolatedBlindSolveCoordinator

    engine = IsolatedBlindSolveCoordinator(engine_mode="sapience", engine_commit=commit)
    results = []
    for row in rows:
        try:
            import hashlib

            from mie.service.blind_coordinator import BlindSolveRequest

            typed = BlindSolveRequest.model_validate(row)
            rec = engine.solve_one(typed)
            canonical = json.dumps(
                typed.model_dump(mode="json"),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            if rec.input_sha256 != hashlib.sha256(canonical).hexdigest():
                raise ValueError("input hash")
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

    if mode in ("difficulty", "identity", "grade"):
        from mie.service import math_service_v1 as api

        if mode == "identity":
            from mie.archimedes.student_contract import export_student_input_schema

            return {
                "math": api.CONTRACT_VERSION,
                "student": export_student_input_schema(),
                "sympy": s.__version__,
            }
        if mode == "grade":
            from mie.archimedes.registry import PersistentVerifiedRegistry

            db = Path.cwd().parent / data["registry"]
            if not db.is_file():
                raise ValueError("missing registry")
            return api.grade_trusted_submission(
                registry=PersistentVerifiedRegistry(db), **data["submission"]
            )
        return [api.estimate_difficulty(**item) for item in data]
    if mode == "construct":
        import random

        from mie.synthesis.composable_engine import _build_function_family

        rng = random.Random(data["seed"])
        pool = []
        for _ in range(160):
            v, linear, _, _ = _build_function_family(rng, "linear")
            w, power, _, _ = _build_function_family(rng, "power")
            m = int(linear.diff(v))
            b = int(linear.subs(v, 0))
            n = int(s.degree(power, w))
            if 1 <= b <= 6 and 1 <= b + 2 * m <= 8:
                # Fit a power response with zero baseline after compensating linear drift.
                gain = s.expand(power - power.diff(w).subs(w, 0) * w)
                signal = s.cancel(2 * gain / gain.subs(w, 1))
                for reverse in (False, True):
                    response = s.expand(
                        linear.subs(v, 2 - signal if reverse else signal)
                    )
                    if s.simplify(signal - 2 * w**n) != 0:
                        raise ValueError("shape")
                    pool.append(
                        [b, m, n, reverse, str(s.integrate(response, (w, 0, 1)))]
                    )
        return pool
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

    if mode == "arch":
        import uuid

        from mie.archimedes import verify_graph_spec
        from mie.archimedes.registry import PersistentVerifiedRegistry

        path = Path.cwd().parent / ("review-" + uuid.uuid4().hex + ".sqlite")
        registry = PersistentVerifiedRegistry(path)
        graph = data["graph"]

        def check_plot(expr):
            return asdict(
                verify_graph_spec(
                    expr=expr,
                    var=x,
                    trace_points=tuple(map(tuple, graph["points"])),
                    rel_tol=0.001,
                    claimed_y_intercept=graph["height"],
                )
            )

        fn = read(graph["expression"])
        trace = check_plot(fn)
        bad = check_plot(fn + 1)
        tasks = data["tasks"]
    elif mode == "structured":
        tasks = data
    else:
        raise ValueError("mode")
    out = []
    for row in tasks:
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
        if mode == "structured":
            out.append(asdict(verify(spec, registry=VerifiedQuestionRegistry())))
            continue
        from dataclasses import replace

        from mie.archimedes.kernel import (
            ObligationBundle,
            canonical_content_hash,
            solve_and_verify,
        )

        bundle = ObligationBundle(
            exam_id=data["binding"],
            question_id=row["id"],
            part_id="a",
            context=data["binding"],
            prompt_text=row["prompt"],
            expr=spec.expr,
            var=x,
            goal=op,
            params=params,
            options=opts,
            key=key,
            claimed_answer=spec.claimed_answer,
            rubric=tuple(row["notes"]),
            marks=1,
        )
        proof = solve_and_verify(bundle)
        safe = asdict(proof)
        safe.pop("proof_token", None)
        if proof.status == "verified":
            registry.register_proof(proof)
            reader = PersistentVerifiedRegistry(path)
            reader.register_proof(proof)
            safe["stale"] = reader.grade_submission(
                question_id=row["id"],
                content_version=2,
                part_id="a",
                student_expr_raw="0",
            )["status"]
            safe["roundtrip"] = reader.grade_submission(
                question_id=row["id"],
                content_version=1,
                part_id="a",
                student_expr_raw=str(spec.claimed_answer),
            )["marks_awarded"]
            if not out:
                changed = replace(bundle, prompt_text="different prompt")
                if canonical_content_hash(changed) == proof.content_hash:
                    raise ValueError("prompt binding")
                for other in [
                    replace(proof, proof_token="invalid"),
                    solve_and_verify(changed),
                ]:
                    try:
                        reader.register_proof(other)
                    except ValueError:
                        continue
                    raise ValueError("invalid registration")
        out.append(safe)
    if mode == "arch":
        return {"proofs": out, "registry": path.name, "graph": trace, "negative": bad}
    return out


if __name__ == "__main__":
    mode, commit = sys.argv[1:]
    data = json.load(sys.stdin)
    if mode == "pdf":
        result = packet(data, commit)
    elif mode == "blind":
        result = blind(data, commit)
    elif mode == "written":
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "duties", Path(__file__).with_name("duties.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.execute(data)
    else:
        result = author(mode, data)
    print(json.dumps(result))
