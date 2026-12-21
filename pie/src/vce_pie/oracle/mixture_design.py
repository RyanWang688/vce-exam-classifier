"""Search over conditional success and exposure. All quantities are exact."""

from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product

from .virtuoso import Question, frac, p


@dataclass(frozen=True)
class Mix:
    # Route A and B. Each has a short and a long delivery stratum.
    rates: tuple
    weights: tuple

    @property
    def pooled(self):
        a, b, c, d = self.rates
        u, v = self.weights
        return a * u + b * (1 - u), c * v + d * (1 - v)

    def threshold(self):
        a, b, _c, _d = self.rates
        return (self.pooled[1] - b) / (a - b)


def candidates():
    grid = [F(i, 10) for i in range(2, 10)]
    for a, b, c, d in product(grid, repeat=4):
        if min(a - b, c - d) < F(1, 5) or a <= c or b <= d:
            continue
        for u, v in product(grid, repeat=2):
            if u >= v:
                continue
            yield Mix((a, b, c, d), (u, v))


def infer(profile):
    # Separately constrain pooled reversal or tie, and the common-mix effect.
    if set(profile) - {"reverse", "tie", "parallel", "variable", "interior"}:
        raise ValueError("unknown constraint")
    best = None
    for z in candidates():
        x, y = z.pooled
        a, b, c, d = z.rates
        truth = {
            "reverse": x < y,
            "tie": x == y,
            "parallel": a - c == b - d,
            "variable": a - c != b - d,
            "interior": 0 < z.threshold() < 1,
        }
        if x > y or not all(truth[i] for i in profile):
            continue
        score = (min(a - c, b - d), abs(y - x), -z.threshold().denominator)
        if best is None or score > best[0]:
            best = score, z
    if not best:
        return None
    return best[1]


def exercise(z):
    a, b, c, d = z.rates
    u, v = z.weights
    x, y = z.pooled
    f = frac
    rate = lambda r: str(int(100 * r)) + "%"
    table = (
        "#align(center,table(columns:(1fr,1fr,1fr),align:center,inset:7pt,stroke:(x:none,y:0.5pt),[*Service*],[*Local*],[*Regional*],[A],["
        + rate(a)
        + "],["
        + rate(b)
        + "],[B],["
        + rate(c)
        + "],["
        + rate(d)
        + "]))"
    )
    intro = (
        "A courier compares two delivery services. Each parcel is either local or regional. The table gives the probability of on-time delivery for each combination of service and destination.\n\n"
        + table
        + f"\n\nOf the parcels sent by A, {rate(u)} are local. Of those sent by B, {rate(v)} are local. Select one parcel at random from those sent by A."
    )
    parts = []
    # Derive questions and scoring obligations from the truth of competing comparisons.
    parts.append(
        p(
            "Find the probability that the selected parcel is local and arrives on time.",
            f"Multiply the local share by the conditional rate, ${f(u)} times {f(a)}={f(u * a)}$.",
        )
    )
    parts.append(
        p(
            "Find the probability that the parcel arrives on time.",
            f"Include the regional contribution ${f(1 - u)} times {f(b)}$.",
            f"The total probability is ${f(x)}$.",
        )
    )
    parts.append(
        p(
            "Given that the parcel arrives on time, find the probability that it is local.",
            "Divide the joint probability from part a by the total probability from part b.",
            f"The result is ${f(u * a / x)}$.",
        )
    )
    result = (
        "B has the higher overall rate" if y > x else "The two overall rates are equal"
    )
    parts.append(
        p(
            "A manager claims that A must have a higher overall on-time rate because it performs better for both destinations. Evaluate this claim using the current parcel mix.",
            f"For B the rate is ${f(v)} times {f(c)} + {f(1 - v)} times {f(d)}={f(y)}$.",
            f"{result}, so the claim is false.",
            "The two weighted averages give different weights to local deliveries. B has the larger proportion of these easier deliveries.",
            lines=5,
        )
    )
    parts.append(
        p(
            "The fraction of local parcels for A is now $q$. B retains its original mix. Find the values of $q$ for which A has the higher overall on-time rate.",
            f"The new rate for A is ${f(b)}+{f(a - b)} q$.",
            f"Require this to exceed ${f(y)}$, giving ${f(z.threshold())}<q<=1$.",
            lines=4,
        )
    )
    gap = min(a - c, b - d)
    fixed = a - c == b - d
    prompt = "Both services now handle the same fraction of local parcels. "
    prompt += (
        "Show that the difference in their overall rates is independent of that fraction."
        if fixed
        else "Find the smallest possible advantage of A over B in overall on-time probability. State when it occurs."
    )
    arg = (
        "This is constant because the two differences coincide."
        if fixed
        else "The minimum is at the endpoint with the smaller conditional advantage."
    )
    when = (
        ""
        if fixed
        else (
            " for an entirely local mix"
            if a - c < b - d
            else " for an entirely regional mix"
        )
    )
    parts.append(
        p(
            prompt + " Allow the common fraction to take any value from zero to one.",
            f"With a common local fraction $r$ the difference is ${f(a - c)} r + {f(b - d)} (1-r)$.",
            arg,
            f"The advantage is ${f(gap)}$" + when + ".",
            lines=5,
        )
    )
    return Question(
        intro,
        parts,
        3,
        "Assume that the probabilities in the table remain unchanged.",
        "Allow a probability tree or a table of natural frequencies. Use the same weights for the two services only in the final comparison.",
    )
