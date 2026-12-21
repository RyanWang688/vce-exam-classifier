"""Author lane only. Typed obligations to ARCHIMEDES. Never award pedagogical marks."""

import re
from dataclasses import asdict

import sympy as s
from mie.archimedes.kernel import CanonicalDomain, ObligationBundle, solve_and_verify

X = s.Symbol("x", real=True)
R = s.Rational


def find(pattern, text):
    match = re.search(pattern, text)
    if not match:
        raise ValueError("unsupported notation")
    return match.groups()


def last(p):
    return R(find(r"\$(-?\d+(?:/\d+)?)\$", p["criteria"][-1])[0])


def trig(raw):
    pattern = r"(cos|sin)(?:\^(\d+))?\s*\(x\)"
    if re.sub(pattern, "", raw).strip():
        raise ValueError("trig basis")
    return s.prod(
        (s.sin if fn == "sin" else s.cos)(X) ** int(n or 1)
        for fn, n in re.findall(pattern, raw)
    )


def execute(payload):
    rows = []
    for q in payload["questions"]:
        parts = q["parts"]
        stem = q["context"]
        family = q["family"]
        obligations = [[] for _ in parts]

        def check(
            i,
            op,
            expr,
            value,
            interval=None,
            parts=parts,
            q=q,
            stem=stem,
            obligations=obligations,
            **params,
        ):
            p = parts[i]
            dom = (
                CanonicalDomain("closed", *interval)
                if interval
                else CanonicalDomain("reals")
            )
            task = ObligationBundle(
                exam_id=payload["binding"],
                question_id=q["id"],
                part_id=p["id"],
                context=stem + "\n" + q["continuation"],
                prompt_text=p["prompt"],
                expr=expr,
                var=X,
                goal=op,
                params=params,
                domain=dom,
                claimed_answer=value,
                rubric=tuple(p["criteria"]),
                marks=p["marks"],
                uses=tuple(payload["edges"].get(p["id"], [])),
                graph_hash=payload["graphs"].get(q["id"], ""),
            )
            proof = asdict(solve_and_verify(task))
            proof.pop("proof_token", None)
            obligations[i].append(
                {
                    "operation": op,
                    "expr": str(expr),
                    "domain": dom.to_canonical_dict(),
                    "params": {k: str(v) for k, v in params.items()},
                    "proof": proof,
                }
            )

        def evaluate(i, expr, at, value):
            check(i, "evaluate", expr, value, at=at)

        def integral(i, expr, a, b, value):
            check(i, "definite_integral", expr, value, (a, b))

        def slope(i, expr, at, value):
            check(i, "tangent_gradient", expr, value, at=at)

        def roots(i, expr, values, interval=None):
            check(i, "solve_equation", expr, tuple(values), interval)

        error = None
        try:
            if family == "substitution":
                t = payload["figures"]["B1"]["opening"]
                u, end = {
                    "sin": (s.sin(X), s.pi / 2),
                    "cos": (s.cos(X), s.pi / 2),
                    "power": (X**2, 1),
                }[t["basis"]]
                base = t["b"] + t["m"] * u
                g = base ** (t["n"] - 1) * u.diff(X)
                check(0, "differentiate", base ** t["n"], t["n"] * t["m"] * g)
                value = R(t["value"])
                integral(
                    1,
                    g if t["direct"] else value * g,
                    0,
                    end,
                    value if t["direct"] else 1,
                )
            elif family == "graphs":
                f, g = payload["figures"]["finite"]
                feasible = set(range(1, 7))
                for i, p in enumerate(parts):
                    word = find(r"\$([fg][fg()x]+)(?:=|\$)", p["prompt"])[0]

                    def image(v, word=word, f=f, g=g):
                        for t in reversed(re.findall("[fg]", word)):
                            v = (f if t == "f" else g)[v - 1]
                        return v

                    if i < len(parts) - 1:
                        target = int(find(r"=(\d+)\$", p["prompt"])[0])
                        actual = {v for v in range(1, 7) if image(v) == target}
                        claimed = set(map(int, re.findall(r"\d+", p["criteria"][0])))
                        # Check the exact solution set via its vanishing polynomial.
                        roots(i, s.prod(X - v for v in actual), sorted(claimed), (1, 6))
                        feasible &= actual
                    else:
                        (v,) = feasible
                        evaluate(
                            i,
                            s.interpolate([(j, image(j)) for j in range(1, 7)], X),
                            v,
                            last(p),
                        )
            elif family == "claim":
                if "pump" in stem:
                    a, b = map(int, re.findall(r"\$(\d+)\$ litres", stem))
                    n, m = [
                        int(v.replace("one", "1"))
                        for v in re.findall(
                            r"(?:for|lasts) \$?(one|\d+)\$? minute",
                            stem + parts[1]["prompt"],
                        )
                    ]
                else:
                    a, b = [R(v, 100) for v in re.findall(r"(\d+)%", stem)]
                    n, m = map(
                        int,
                        re.findall(r"\$(\d+)\$ students", stem + parts[1]["prompt"]),
                    )
                mean = (n * a + X * b) / (n + X)
                evaluate(0, mean, n, last(parts[0]))
                evaluate(1, mean, m, last(parts[1]))
                roots(2, mean - last(parts[0]), [n], (1, 100))
            elif family == "distribution":
                a, b, n = map(int, find(r"(\d+)/(\d+).*?in \$(\d+)", stem))
                prob = R(a, b)
                if len(parts) == 3:
                    evaluate(
                        0,
                        n * X,
                        prob,
                        R(find(r"=\s*(\d+(?:/\d+)?)", parts[0]["criteria"][0])[0]),
                    )
                one = R(find(r"=\s*(\d+(?:/\d+)?)\$", parts[-2]["criteria"][-1])[0])
                check(-2, "binomial_prob", None, one, n=n, p=prob, k=1)
                evaluate(-1, one / (1 - (1 - X) ** n), prob, last(parts[-1]))
            elif family == "inverse":
                a, k, b = map(int, find(r"=(\d+) e\^\((-?\d+)x\)\+(\d+)", stem))
                inverse = s.log((X - b) / a) / k
                evaluate(0, a * X + b, 0, b)
                check(1, "inverse_function", a * s.exp(k * X) + b, inverse)
                if len(parts) == 3:
                    slope(2, inverse, a + b, last(parts[2]))
            elif family == "motion":
                sign, a, b, t = find(
                    r"v\(t\)=(-?)\(t-(\d+)\) \(t-(\d+)\).*?<=t<=(\d+)", stem
                )
                a, b, t = map(int, (a, b, t))
                v = (-1 if sign else 1) * (X - a) * (X - b)
                pos = s.integrate(v, X)
                i = int("rest?" in parts[0]["prompt"])
                if i:
                    roots(0, v, [a, b], (0, t))
                values = [
                    R(z)
                    for z in re.findall(r"-?\d+(?:/\d+)?", parts[i]["criteria"][-1])
                ]
                for (l, h), value in zip([(0, a), (a, b), (b, t)], values, strict=True):
                    integral(i, v, l, h, value)
                if not i:
                    evaluate(1, X, sum(map(abs, values)), last(parts[1]))
                visits = [v for v in s.solve(pos, X) if v.is_real and 0 < v <= t]
                roots(2, pos, [0, *visits], (0, t))
                evaluate(2, X, len(visits), last(parts[2]))
            elif family == "parameter":
                k = s.Symbol("k", real=True)
                text = find(r"f\(x\)=([^$]+)", stem)[0].replace(" ", "")
                # Restricted polynomial grammar, never evaluate a string.
                fn = s.Integer(0)
                for term in re.findall(r"[+-]?[^+-]+", text):
                    match = re.fullmatch(
                        r"([+-]?)(\d*)(k(?:\^\d)?)?(x(?:\^\d)?)?", term
                    )
                    if not match:
                        raise ValueError("monomial")
                    z, c, u, w = match.groups()
                    fn += (
                        (-1 if z == "-" else 1)
                        * int(c or 1)
                        * k ** (int(u[-1]) if u and len(u) > 1 else int(bool(u)))
                        * X ** (int(w[-1]) if w and len(w) > 1 else int(bool(w)))
                    )
                probes = []
                for i, part in enumerate(parts):
                    expr = find(r"\$([^$]+)\$", part["prompt"])[0]
                    name, _, rhs = expr.partition("=")
                    if name.startswith("integral"):
                        low, high = map(
                            int,
                            find(r"^integral_\((-?\d+)\)\^(-?\d+) f\(x\) dif x$", name),
                        )
                        obs = s.integrate(fn, (X, low, high))
                    else:
                        prime, loc = find(r"^f('?)\((-?\d+)\)$", name)
                        obs = (fn.diff(X) if prime else fn).subs(X, int(loc))
                    probes.append((obs - (R(rhs) if i < 2 else 0)).subs(k, X))
                first, second, target = probes
                for i, f in enumerate([first, second]):
                    vals = find(r"\{([^}]+)\}", " ".join(parts[i]["criteria"]))[0]
                    roots(i, f, [R(z.strip()) for z in vals.split(",")])
                (chosen,) = set(s.solve(first, X)) & set(s.solve(second, X))
                evaluate(2, target, chosen, last(parts[2]))
            elif family == "density":
                raw = find(r"F'\(x\)=([^$]+)", parts[1]["prompt"])[0]
                fn = trig(raw)
                bases = []
                for unit in re.findall(r"u_\d \(x\)=([^,$]+)", stem):
                    unit = unit.strip().rstrip(".")
                    basis = trig(unit) if unit.strip() != "x" else X
                    bases.append(basis)
                    check(0, "differentiate", basis, s.expand_trig(basis.diff(X)))
                coeffs = [
                    R(z)
                    for z in re.findall(
                        r"[ABC]=(-?\d+(?:/\d+)?)", parts[1]["criteria"][-1]
                    )
                ]
                anti = sum(c * v for c, v in zip(coeffs, bases, strict=True))
                check(1, "differentiate", anti, fn)
                factor, with_pi = find(
                    r"lambda=(\d+(?:/\d+)?)( \(pi\)\^\(-1\))?\$",
                    parts[2]["criteria"][-1],
                )
                weight = R(factor) / (s.pi if with_pi else 1)
                integral(2, fn * weight, 0, s.pi / 2, 1)
                tail = find(r"\$([^$]+)\$", parts[3]["criteria"][-1])[0].replace(
                    " ", ""
                )
                if "sqrt" in tail:
                    comp, m = find(r"^(1-)?(\d+/\d+)sqrt\(2\)$", tail)
                    answer = 1 - R(m) * s.sqrt(2) if comp else R(m) * s.sqrt(2)
                elif "pi" in tail:
                    mult, offset, amount = find(
                        r"^(\d+/\d+)\(pi\)\^\(-1\)\((-?\d+)\+(\d+)pi\)$", tail
                    )
                    answer = R(mult) * (R(offset) + R(amount) * s.pi) / s.pi
                elif re.fullmatch(r"\d+/\d+", tail):
                    answer = R(tail)
                else:
                    raise ValueError("tail notation")
                integral(3, fn * weight, s.pi / 4, s.pi / 2, answer)
            elif family == "geometry":
                shape = payload["figures"]["B1"]
                w, h = shape["root"], shape["vertex"][1]
                y = h * (1 - X**2 / w**2)
                area = X * y / 2
                roots(0, y, [w], (0, w))
                roots(1, area, [0, w], (0, w))
                roots(2, area.diff(X), [w / s.sqrt(3)], (0, w))
                evaluate(2, area, w / s.sqrt(3), w * h / (3 * s.sqrt(3)))
                evaluate(3, area, R(2 * w, 3), R(5 * w * h, 27))
            elif family == "trigonometry":
                b, a, t = map(
                    int, find(r"D\(t\)=(\d+)-(\d+) cos\(\(pi t\)/(\d+)", stem)
                )
                f = b - a * s.cos(s.pi * X / t)
                evaluate(0, f, t, b + a)
                roots(1, f - b - R(a, 2), [R(2 * t, 3), R(4 * t, 3)], (0, 2 * t))
                slope(2, f, R(t, 2), a * s.pi / t)
                for m in [3, 5]:
                    evaluate(3, f - b - R(a, 2), R(m * t, 4), a * (s.sqrt(2) - 1) / 2)
            elif family == "probability":
                b = int(find(r"f\(x\)=k\((\d+)-x", stem)[0])
                f = 2 * (b - X) / b**2
                survival = (1 - X / b) ** 2
                check(0, "pdf_normalize", f, 1, (0, b))
                check(1, "differentiate", survival, -f)
                evaluate(2, survival / survival.subs(X, R(b, 2)), R(3 * b, 4), R(1, 4))
                integral(3, survival**2, 0, b, R(b, 5))
                check(4, "pdf_mean", f, R(b, 3), (0, b))
            elif family == "calculus":
                b = int(find(r"r\(t\)=(\d+)-t", stem)[0])
                stored = 4 * b + b * X - X**2 / 2
                cap = 4 * b + R(b * b, 4)
                evaluate(0, stored, b, 4 * b + R(b * b, 2))
                check(1, "average_value", stored, 4 * b + R(b * b, 3), (0, 2 * b))
                roots(2, stored - cap, [b * (1 - 1 / s.sqrt(2))], (0, b))
                check(3, "differentiate", cap - (X - b) ** 2 / 2, b - X)
                roots(
                    4, (b - X) ** 2 / 2 + 4 * b - cap, [b * (1 - 1 / s.sqrt(2))], (0, b)
                )
            elif family == "functions":
                n = int(find(r"f\(t\)=t\^\((\d+)", stem)[0])
                f = X**n * s.exp(-X)
                check(0, "differentiate", f, X ** (n - 1) * (n - X) * s.exp(-X))
                evaluate(1, f, n, n**n * s.exp(-n))
                evaluate(2, f.subs(X, X + 1) / f, 1 / (s.exp(R(1, n)) - 1), 1)
                gap = s.Symbol("s", positive=True)
                evaluate(
                    3, (1 + gap / X) ** n * s.exp(-gap), gap / (s.exp(gap / n) - 1), 1
                )
                check(
                    4,
                    "differentiate",
                    n * s.log((n + X) / (n - X)) - 2 * X,
                    2 * X**2 / (n * n - X**2),
                )
            elif family == "calibration":
                t = payload["figures"]["B1"]["program"]
                base, jump, n, T, k = [t[v] for v in ["base", "jump", "n", "time", "k"]]
                flow = base + jump * (X / T) ** n
                slope(0, t["b"] + t["m"] * X, 1, t["m"])
                if t["inverse"]:
                    roots(1, flow - base - R(jump, 2), [T * 2 ** (-R(1, n))], (0, T))
                else:
                    slope(1, flow, T, R(jump * n, T))
                integral(2, flow, 0, T, T * R(t["mu"]))
                if t["target"] == "mean":
                    integral(
                        3,
                        base + jump * X / T - flow,
                        0,
                        T,
                        T * (base + R(jump, 2) - R(t["mu"])),
                    )
                else:
                    roots(
                        3, flow.diff(X) - R(jump, T), [T * n ** (-R(1, n - 1))], (0, T)
                    )
                roots(4, base + jump / (X + 1) - (base + R(jump, k + 1)), [k])
            else:
                error = "no compiler"
        except (
            ArithmeticError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            NotImplementedError,
        ) as exc:
            error = str(exc)
        for p, tasks in zip(parts, obligations, strict=True):
            states = {t["proof"]["status"] for t in tasks}
            status = (
                "UNSUPPORTED"
                if not states
                else "CONFLICT"
                if "failed" in states
                else "SUBCLAIMS_CHECKED"
                if states == {"verified"}
                else "UNRESOLVED"
            )
            rows.append(
                {
                    "id": p["id"],
                    "marks": p["marks"],
                    "tasks": tasks,
                    "status": status,
                    "error": error,
                    "requires_review": True,
                }
            )
    return rows
