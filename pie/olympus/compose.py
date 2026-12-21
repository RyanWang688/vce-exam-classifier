"""Joint planning over calibration direction, response, evidence, budget and task dependency."""

import random
from fractions import Fraction as F

from choices import node
from engines import require
from vce_pie.oracle.virtuoso import Question, frac, p, plot
from vce_pie.oracle.written_exam import outline


def budget(ki, domain, seed):
    prior = ki["exams"]["1"]["blueprint"]["aos_mark_share"]

    def loss(t):
        g, m, i, p, k, d, _ = t
        est = [g + min(i, 4), k - 2, m + i - min(i, 4) + d - 4 + 2 + 5, p + 4]
        return sum(
            abs(prior[f"VCE.MM.U34.AOS{n}"]["mean"] - s / 40)
            for n, s in enumerate(est, 1)
        )

    available = [t for _, t in outline(domain) if t[1] and t[4] and not t[6]]
    top = sorted(available, key=loss)
    return random.Random(seed).choice(
        [t for t in top if loss(t) <= loss(top[0]) + 0.06]
    )


def design(seed, ki, pool, arm, advice=None):
    e = ki["exams"]["2"]
    r = random.Random(seed)
    require(pool and e["objects"] and e["dependency"] > 0, "no mathematical candidates")
    b, m, n, reverse, mu = r.choice(pool)
    base = b + 2 * m if reverse else b
    jump = -2 * m if reverse else 2 * m
    require(F(mu) == base + F(jump, n + 1), "construction mismatch")
    # Vary representation and unknown. Require endpoint readings where the visual budget allows it.
    visual = (
        e["visual"]["VCE.MM.U34.AOS1"] > 0
        and e["blueprint"]["mark_share_with_figure"]["mean"] > 0
        and arm != "C"
    )
    unit, quantity, system = r.choice(
        [
            ("litres", "volume", "A dosing pump delivers liquid"),
            ("kilograms", "mass", "A feeder dispenses grain"),
        ]
    )
    _lo, hi = sorted([b, b + 2 * m])
    source = f"$F(0)={b}$ and $F(2)={b + 2 * m}$."
    if visual:
        source = "Its calibration is shown below.\n\n" + plot(
            lambda x: b + m * x,
            -0.45,
            2.55,
            -0.65,
            hi + 1,
            list(range(1, 3)),
            list(range(1, hi + 1)),
            points=[(0, 2), (0, b, ""), (2, b + 2 * m, "")],
            unit=24,
        )
    stem = (
        f"{system} at a rate of $F(x)$ {unit} per minute. The calibration $F$ is affine in the dial position $x$, where $0<=x<=2$. "
        + source
    )
    dial = ("2-" if reverse else "") + f"2(t/T)^{n}"
    response = f"{base}{jump:+d}(t/T)^{n}"
    time = r.randint(2, 5) * (n + 1)
    total = frac(time * F(mu))
    rule = f"$F(x)={b}{m:+d}x$."
    parts = [
        p("Obtain the rule for $F$.", f"The slope is $({b + 2 * m}-{b})/2={m}$.", rule)
    ]

    def add(prompt, *marks):
        parts.append(p(prompt, *marks))

    # Choose an inverse or differential observation before inferring the operating duration.
    context = f"During a run of $T$ minutes, $x={dial}$ for $0<=t<=T$."
    inverse = r.random() < e["facility"]["VCE.MM.U34.AOS1"][1]
    match = None
    if advice:
        from recommend import align

        match = align(advice, visual)
        inverse = "inverse_function" in match["objects"]
    if inverse:
        add(
            context
            + f" At what fraction of the run is the rate ${base + jump // 2}$ {unit} per minute?",
            f"The rate is ${response}$.",
            "Solve $(t/T)^" + str(n) + "=1/2$.",
            "The fraction is $2^(-1/" + str(n) + ")$.",
        )
    else:
        add(
            context
            + " Determine the greatest magnitude of the rate of change of the delivery rate, in terms of $T$. Justify the time at which this occurs.",
            f"The rate is ${response}$.",
            f"Its derivative is ${jump * n}/T (t/T)^({n - 1})$.",
            # the stated result (last value of the last criterion) must be what the part asks for: the greatest magnitude
            f"The magnitude increases on the run, so at $t=T$ it reaches its greatest value ${abs(jump * n)}/T$ {unit} per minute squared.",
        )
    add(
        f"The total {quantity} delivered is ${total}$ {unit}. Determine $T$.",
        "Integrate the delivery rate over the full run.",
        f"Total $=({base}{jump:+d}/{n + 1})T={frac(F(mu))}T$.",
        f"$T={time}$ minutes.",
    )
    linear = f"{base}{jump:+d}t/T"
    # t = T (1/n)^(1/(n-1)), written as a student would ('3', '12/sqrt(3)'), not '6 (1/2)^(1/1)'
    equal = frac(F(time, 2)) if n == 2 else f"{time}/sqrt(3)" if n == 3 else f"{time} (1/{n})^(1/{n - 1})"
    if "average_value" in match["objects"] if match else r.random() < 0.5:
        add(
            # part d uses the T found in part c: say so, or a student working with general T is marked against a number
            "The dial is moved uniformly between the same endpoints over the same duration. Using the value of $T$ found in part c, compare the total delivery with the original run.",
            f"Uniform motion gives rate ${linear}$.",
            f"The mean is ${base + jump // 2}$ {unit} per minute.",
            f"The change is ${frac(time * (base + jump // 2 - F(mu)))}$ {unit} (new minus original).",
        )
        target = "mean"
    else:
        add(
            "Compare the original run with uniform dial motion between the same endpoints in the same time. Using the value of $T$ found in part c, at what time do their delivery rates change equally fast?",
            f"The uniform programme gives derivative ${jump}/T$.",
            f"Equate to ${jump * n}/T (t/T)^({n - 1})$, so $t=T (1/{n})^(1/{n - 1})$.",
            f"With $T={time}$, only $t={equal}$ minutes lies in the run.",
        )
        target = "derivative"
    # Solve an inverse constraint on a whole family rather than a second example.
    k = r.randint(2, 5)
    threshold = frac(base + F(jump, k + 1))
    relation = "at least" if jump > 0 else "at most"
    add(
        f"Replace the exponent ${n}$ in the original dial rule by any real $a>=1$, keeping the duration fixed. For which $a$ is the mean delivery rate {relation} ${threshold}$ {unit} per minute? Give a reason for the direction of the inequality.",
        f"Mean $={base}{jump:+d}/(a+1)$.",
        f"Since $a+1>0$ and the coefficient is {'positive' if jump > 0 else 'negative'}, the condition is $1/(a+1)>=1/{k + 1}$.",
        f"Together with the lower bound this gives $1<=a<={k}$.",
    )
    question = Question(
        stem,
        parts,
        2,
        context
        + " Use the same calibration and original dial rule unless otherwise indicated.",
        "Accept substitution with normalised time. Carry forward a consistent calibration error. Distinguish the dial position, delivery rate and accumulated amount.",
    )
    graph = {
        "role": "essential" if visual else "none",
        "ranges": [[-0.45, 2.55], [-0.65, hi + 1]],
        "units": unit + " per minute",
        "height": b,
        "expression": ["add", b, ["mul", m, "x"]],
    }
    return question, {
        **({"suggestion": match["id"]} if match else {}),
        "graph": graph,
        "b": b,
        "m": m,
        "n": n,
        "base": base,
        "jump": jump,
        "inverse": inverse,
        "time": time,
        "target": target,
        "k": k,
        "mu": mu,
        "unit": unit,
    }


def adapt_mc(mc, seed, ki, pool, previous=None, guided=False):
    r = random.Random(314 + seed)
    # Compose an affine map with an integral power in either order, then choose a target.
    e = ki["exams"]["2"]
    weights = e["blueprint"]["aos_mark_share"]
    verbs = ki["errors"]
    seen = set()
    if guided:
        from recommend import allocate

        keep, ops = allocate(weights, r)
    for item in mc:
        if guided:
            if item["family"] in keep:
                continue
            planned = ops.pop()
        elif item["family"] not in (
            "slope",
            "secant",
            "average",
            "integral",
            "composition",
            "normal line",
        ):
            continue
        for _ in range(150):
            b, m, n, reverse, _ = r.choice(pool)
            u = r.choice([1, 2, 3])
            op = (
                planned
                if guided
                else r.choices(
                    [
                        "evaluate",
                        "tangent_gradient",
                        "average_value",
                        "definite_integral",
                    ],
                    weights=[
                        weights["VCE.MM.U34.AOS1"]["mean"],
                        weights["VCE.MM.U34.AOS3"]["mean"],
                        0.15,
                        0.20,
                    ],
                )[0]
            )
            layer = (
                r.choice(["none", "offset", "contrast", "product", "accumulation"])
                if previous is not None
                else "none"
            )
            if guided and layer == "contrast" and not reverse and m == 1:
                continue
            signature = (reverse, layer, op)
            if signature in seen or (
                previous is not None and list(signature) in previous
            ):
                continue
            # After composition: either (b+mx)^n or b+mx^n. Expand to a bounded polynomial AST.
            from math import comb

            coeff = (
                [comb(n, i) * m**i * b ** (n - i) for i in range(n + 1)]
                if reverse
                else [b] + [0] * (n - 1) + [m]
            )
            if layer == "offset":
                coeff[0] += b
                coeff[1] += m
            elif layer == "contrast":
                coeff[n] -= 1
            elif layer == "product":
                coeff = [0, *coeff]
            elif layer == "accumulation":
                coeff = [0, *[F(c, j + 1) for j, c in enumerate(coeff)]]
            expr = node(coeff[0])
            for i, c in enumerate(coeff[1:], 1):
                if c:
                    expr = ["add", expr, ["mul", node(c), ["pow", "x", i]]]
            val = sum(c * u**i for i, c in enumerate(coeff))
            slope = sum(i * c * u ** (i - 1) for i, c in enumerate(coeff) if i)
            avg = sum(F(c * u**i, i + 1) for i, c in enumerate(coeff))
            candidates = {
                "evaluate": val,
                "tangent_gradient": slope,
                "average_value": avg,
                "definite_integral": u * avg,
            }
            wrong = [
                (
                    v,
                    "Use the " + k.replace("_", " "),
                    verbs["wrong_quantity_or_substitution"],
                )
                for k, v in candidates.items()
                if k != op
            ]
            other = b + m * u**n if reverse else (b + m * u) ** n
            wrong.extend(
                [
                    (
                        other,
                        "Evaluate only the reverse composition"
                        if guided
                        else "Evaluate the reverse composition",
                        verbs["transformation_order"],
                    ),
                    (-candidates[op], "Reverse the sign", verbs["sign_error"]),
                    (
                        val - coeff[0],
                        "Report only the change in height",
                        verbs["algebraic_manipulation"],
                    ),
                    (
                        F(slope, n),
                        "Divide the gradient by the exponent"
                        if guided
                        else "Omit the power factor in the derivative",
                        verbs["derivative_or_tangent_concept"],
                    ),
                    (
                        avg - coeff[0],
                        "Omit the constant from the mean",
                        verbs["area_or_integral_setup"],
                    ),
                ]
            )
            opts = [(candidates[op], "")]
            for v, label, _ in sorted(wrong, key=lambda t: -t[2] * r.random()):
                if v not in [z[0] for z in opts]:
                    opts.append((v, label))
                if len(opts) == 5:
                    break
            if len(opts) < 5 or any(abs(v) > 5000 for v, _ in opts):
                continue
            seen.add(signature)
            break
        else:
            raise ValueError("choice synthesis exhausted")
        goal = {
            "evaluate": f"$h({u})$",
            "tangent_gradient": f"$h'({u})$",
            "average_value": f"the mean value of $h$ on $[0,{u}]$",
            "definite_integral": f"$integral_0^{u} h(x) dif x$",
        }[op]
        name = "g(f(x))" if reverse else "f(g(x))"
        rule = f"({b}{m:+d}x)^{n}" if reverse else f"{b}{m:+d}x^{n}"
        if layer == "offset":
            name += " + f(x)"
            rule += f" + ({b}{m:+d}x)"
        elif layer == "contrast":
            name += " - g(x)"
            rule += f" - x^{n}"
        elif layer == "product":
            name = "x (" + name + ")"
            rule = "x (" + rule + ")"
        elif layer == "accumulation":
            name = "integral_0^x " + name.replace("x", "t") + " dif t"
            rule = " + ".join(f"({frac(c)}) x^{j}" for j, c in enumerate(coeff) if c)
        if previous is not None:
            item["operator_path"] = list(signature)
        why = {
            "evaluate": "Substitute the given argument.",
            "tangent_gradient": "Differentiate the composition before substituting.",
            "average_value": "Integrate and divide by the interval length.",
            "definite_integral": "Subtract the endpoint values of an antiderivative.",
        }[op]
        opts[0] = (opts[0][0], f"Use $h(x)={rule}$. {why} Result ${frac(opts[0][0])}$.")
        r.shuffle(opts)
        key = "ABCDE"[[v for v, _ in opts].index(candidates[op])]
        item.update(
            stem=f"Let $f(x)={b}{m:+d}x$, $g(x)=x^{n}$ and $h(x)={name}$. Find {goal}.",
            key=key,
            family="compose-" + ("inner" if reverse else "outer") + "-" + op,
            choices=[frac(v) for v, _ in opts],
            notes=[note for _, note in opts],
        )
        item["task"].update(
            expr=expr,
            op=op,
            params={"at": u}
            if op in ("evaluate", "tangent_gradient")
            else {"lo": 0, "hi": u},
            key=key,
            options=[node(v) for v, _ in opts],
            answer=node(candidates[op]),
        )
    if guided:
        require(not ops, "unfilled targets")
