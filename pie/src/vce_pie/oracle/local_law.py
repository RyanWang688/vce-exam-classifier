"""Compose an invertible affine map and a monotone outer operation at a designed contact."""

from dataclasses import dataclass
from fractions import Fraction as F
from random import Random

from .examiner_mechanisms import query


@dataclass(frozen=True)
class Contact:
    context: str
    line: tuple
    prompts: tuple
    keys: tuple
    scheme: tuple
    marks: tuple


def contact(topic, seed, parts, marks, figure, slope=None):
    if parts not in (2, 3) or marks not in (2 * parts, 2 * parts + 1):
        raise ValueError(
            "Use 2 or 3 parts with two marks each and up to one extension mark."
        )
    rng = Random(seed)
    m = rng.randint(2, 5) if slope is None else slope
    if not 2 <= m <= 6:
        raise ValueError("Slope must be in [2,6].")
    a = rng.randint(1, 4)
    if topic == "periodic":
        rule, domain, b, value, d = "sin(pi g(x))", "-1/2 < g(x) < 1/2", 0, 0, "pi"
    elif topic == "logarithm":
        mechanism = query("Exam 1", "logarithm", "domain")[0]
        if mechanism.chain[0] != "domain":
            raise ValueError("No domain mechanism")
        rule, domain, b, value, d = "ln(g(x))", "g(x) > 0", 1, 0, 1
    elif topic == "rational":
        b = rng.randint(2, 4)
        rule, domain, value, d = "1/g(x)", "g(x) > 0", F(1, b), F(-1, b * b)
    elif topic in ("chain-rule", "tangent", "inverse", "polynomial"):
        b, n = rng.randint(2, 4), rng.choice([2, 3, 4])
        rule, domain, value, d = f"g(x)^{n}", "g(x) > 0", b**n, n * b ** (n - 1)
    elif topic == "exponential":
        rule, domain, b, value, d = "exp(g(x))", "all real x", 0, 1, 1
    else:
        raise ValueError("No supported contact law.")
    c = b - m * a
    line = (m, c) if figure else ()
    intro = (
        "Part of the graph of the linear function g is shown."
        if figure
        else f"Let g(x) = {m}x {c:+d}."
    )
    context = f"{intro} Let f(x) = {rule}, restricted to {domain}."
    grad = f"{m}pi" if d == "pi" else F(m * d)
    prompts = [
        f"Determine the unique x for which f(x) = {value}.",
        "Find the gradient of f at this point.",
    ]
    keys = [str(a), str(grad)]
    steps = [
        [
            f"Use the restriction to obtain g(x) = {b}",
            f"Solve the linear equation with slope {m}",
        ],
        [f"Outer derivative at {b} is {d}", f"Multiply by the slope {m} of g"],
    ]
    if topic == "periodic":
        prompts[0] = (
            "Ignoring the restriction, find the least positive period of the sine model."
        )
        keys[0] = str(F(2, m))
        steps[0] = [
            f"Angular speed is {m}pi",
            "Divide a full turn by the angular speed",
        ]
        prompts[1] = "On the restricted domain, find the gradient of f at its zero."
    if topic == "inverse" or parts == 3 and topic != "tangent":
        prompts.append(f"Find the gradient of the inverse function at input {value}.")
        keys.append(f"1/({m}pi)" if d == "pi" else str(1 / grad))
        steps.append(
            ["Reflect the point in y = x", "Take the reciprocal of the nonzero slope"]
        )
    if topic == "tangent":
        prompts.append("Find the y-intercept of the tangent at this point.")
        keys.append(str(value - a * grad))
        steps.append(["Use point-slope form", "Set x equal to zero"])
    if len(keys) > parts:
        prompts[1] += " " + prompts.pop()
        keys[1] += ", " + keys.pop()
        steps[1][1] += " and " + steps.pop()[1].lower()
    if marks > 2 * parts:
        prompts[-1] += " Explain why the gradient has its sign."
        steps[-1].append(
            "The outer derivative here is "
            + ("negative" if topic == "rational" else "positive")
            + " and the inner slope is positive"
        )
    return Contact(
        context, line, tuple(prompts), tuple(keys), tuple(steps), tuple(map(len, steps))
    )
