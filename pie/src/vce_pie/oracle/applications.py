"""Plan long responses from dependencies. Collapse intermediate objectives to fit a budget."""

from dataclasses import dataclass
from fractions import Fraction as F
from random import Random

from .examiner_author import (
    Assessment,
    Condition,
    Intent,
    Mark,
    MathematicalModel,
    Prompt,
    Question,
    validate_design,
)


@dataclass(frozen=True)
class Diagram:
    kind: str
    size: int
    level: int


def applied(topic, seed, parts, marks, figure, parameter=None):
    if not 4 <= parts <= 6 or not 2 * parts <= marks <= 3 * parts:
        raise ValueError("Use 4-6 parts and 2-3 marks per part.")
    rng = Random(seed)
    a = rng.choice([4, 6, 8]) if parameter is None else parameter
    if not 3 <= a <= 10:
        raise ValueError("Use a scale of 3-10.")
    h = rng.choice([2, 4, 6])
    rows = []

    def add(name, text, value, steps, alt, *deps):
        rows.append((name, text, str(value), steps, alt, deps))

    if topic == "density":
        context = (
            "Delivery time X in minutes has density f(x) = k x^2 on [0, b] and zero elsewhere. "
            + (
                "The right boundary is shown on the graph."
                if figure
                else f"Here b = {a}."
            )
        )
        half = F(a, 2)
        k = F(3, a**3)
        add(
            "mass",
            "Find k.",
            k,
            ["Use total area one", f"Integrate to k({a})^3/3", "Isolate k"],
            "Scale X to the unit interval and normalise there.",
        )
        add(
            "tail",
            f"Find P(X > {half}).",
            F(7, 8),
            [
                "Integrate the lower tail",
                "Use the normalisation",
                "Take the complement",
            ],
            "The lower interval is a half-scale copy with one eighth of the mass.",
            "mass",
        )
        if parts == 6:
            add(
                "mean",
                "Calculate the mean delivery time.",
                F(3 * a, 4),
                ["Weight by x", "Integrate the cubic", "Evaluate the endpoints"],
                "Integrate the survival function.",
                "mass",
            )
        change = (
            f"A new service assigns each order independently to this route with probability 1/{h}, "
            f"otherwise to a uniform route on [0, {a}]. Delivery times are independent. "
            f"Call a delivery late if it takes more than {half} minutes. "
        )
        p = F(7, 8 * h) + F(h - 1, 2 * h)
        add(
            "mixture",
            change + "Find the probability of a late delivery.",
            p,
            ["Uniform tail is one half", "Weight both routes", "Add disjoint cases"],
            "Subtract the weighted on-time probability from one.",
            "tail",
        )
        posterior = F(7, 8 * h) / p
        if parts >= 5:
            add(
                "posterior",
                "Given a late delivery, find the probability it used the original route.",
                posterior,
                [
                    "Restrict to late orders",
                    f"Original and late has mass {F(7, 8 * h)}",
                    "Divide by the mixture tail",
                ],
                "Compare the two late-route weights as odds.",
                "mixture",
            )
        add(
            "audit",
            "Two orders are known to be late. Find the probability that exactly one used the original route. Explain why using the dispatch proportions directly would be wrong.",
            2 * posterior * (1 - posterior),
            [
                f"Condition each assignment on lateness to get {posterior}",
                "Count both distinct orders",
                "Late rates differ, so prior shares are biased for this sample",
            ],
            "Remove the two same-route outcomes from one.",
            "posterior" if parts >= 5 else "mixture",
        )
    elif topic == "motion":
        T = a
        context = (
            "A trolley starts at position zero on a straight rail. Its velocity in metres per second is "
            f"v(t) = k(t - T) for 0 <= t <= {3 * T} seconds. "
            + (
                "The graph shows the initial part of its motion."
                if figure
                else f"Here T = {T} and v(0) = -{h}."
            )
        )
        k = F(h, T)
        add(
            "slope",
            "Determine k.",
            k,
            [
                "Locate the velocity zero",
                "Use the initial velocity",
                "Solve for the slope",
            ],
            "Compare changes in speed and time.",
        )
        add(
            "left",
            "How far left of the origin does the trolley travel at most?",
            F(h * T, 2),
            [
                "Identify the change of direction",
                "Take the magnitude of negative area",
                "Evaluate in metres",
            ],
            "Use mean speed before reversal times duration.",
            "slope",
        )
        if parts == 6:
            add(
                "distance",
                "Calculate the total distance travelled.",
                F(5 * h * T, 2),
                [
                    "Split at reversal",
                    "Use positive area after reversal",
                    "Sum the two magnitudes",
                ],
                "Add twice the left excursion to the displacement.",
                "left",
            )
        displacement = F(3 * h * T, 2)
        add(
            "displacement",
            "Determine the final displacement.",
            displacement,
            [
                "Integrate signed velocity",
                "Account for the initial negative contribution",
                "Evaluate in metres",
            ],
            "Use the average of the endpoint velocities times duration.",
            "left",
        )
        change = (
            "A constant drift d metres per second is now added to the velocity throughout the run, "
            f"where 0 <= d <= {h}. The starting point is unchanged. "
        )
        bound = F(h, 2)
        if parts >= 5:
            add(
                "drift",
                change + f"Find the reversal time when d = {bound}.",
                F(T, 2),
                [
                    "Shift the velocity vertically",
                    "Set the result to zero",
                    "Check the sign change",
                ],
                "The halfway velocity lies halfway to the original crossing.",
                "slope",
            )
            change = "For variable d in the stated range, "
        limit = 3 * h * T
        add(
            "rail",
            change
            + f"determine the greatest d for which the trolley stays between {-h * T} and {limit} metres inclusive. Justify safety over the entire run.",
            bound,
            [
                "Positive drift cannot worsen the left excursion",
                f"The convex position has maximum at an endpoint, final position is {displacement} + {3 * T}d",
                f"Impose the right limit {limit} and check the drift range",
            ],
            "Bound each position by its endpoint chord and use the original lower bound.",
            "displacement",
            "left",
        )
    else:
        width = 4 * a
        context = (
            "A rectangular nursery uses a straight wall as one side. The two perpendicular sides have length x metres each. "
            + (
                "The diagram gives the total length of fencing available for the three other sides."
                if figure
                else f"There are {width} metres of fencing."
            )
            + " All fencing is used."
        )
        add(
            "area",
            "Write the enclosed area as a function of x and state the feasible interval for a nondegenerate plot.",
            f"x({width} - 2x), 0 < x < {2 * a}",
            [
                "Subtract both depths",
                "Multiply by the depth",
                "Require both dimensions positive",
            ],
            "Start with a positive frontage and eliminate it.",
        )
        add(
            "optimum",
            "Determine the depth x giving maximum area.",
            a,
            [
                "Differentiate the area",
                "Solve the stationary equation",
                "Establish a strict maximum",
            ],
            "Complete the square.",
            "area",
        )
        if parts == 6:
            add(
                "loss",
                "By how many square metres does the area fall if the optimum depth increases by one metre?",
                2,
                ["Use the optimum", "Evaluate the altered area", "Subtract"],
                "Use the quadratic vertex form.",
                "optimum",
            )
        margin = F(a, 2)
        change = f"A path of width {margin} metres is now reserved inside the plot along the wall only, across its full frontage. "
        optimum = F(5 * a, 4)
        add(
            "path",
            change + "Find the depth that maximises the remaining planting area.",
            optimum,
            [
                f"Use planted depth x - {margin}",
                f"Multiply by {width} - 2x",
                "Maximise on the reduced interval",
            ],
            "The optimum is midway between the two zero-area depths.",
            "area",
        )
        best = F(9 * a * a, 8)
        if parts >= 5:
            add(
                "best",
                "Find that maximum planting area.",
                best,
                [
                    "Use the revised depth",
                    "Recover the frontage",
                    "Multiply planted dimensions",
                ],
                "Evaluate the vertex form.",
                "path",
            )
        cutoff = best - F(9, 8)
        lo, hi = optimum - F(3, 4), optimum + F(3, 4)
        legal = [i for i in range(1, 2 * a) if lo <= i <= hi]
        add(
            "integer",
            f"The builder can use only whole-metre depths. List every feasible depth giving at least {cutoff} square metres of planting. Explain completeness.",
            ", ".join(map(str, legal)),
            [
                f"Use maximum {best} minus twice the squared deviation",
                f"Include the entire interval [{lo}, {hi}]",
                "Retain only admissible integers including equality",
            ],
            "Check neighbouring integers outwards until both sides fail by monotonicity.",
            "path",
        )
    weights = [2] * parts
    for j in range(marks - 2 * parts):
        weights[-1 - j] += 1
    prompts, keys = [], []
    names = [r[0] for r in rows]
    for (name, text, value, steps, alt, deps), n in zip(rows, weights, strict=True):
        prompts.append(Prompt(text, n, name, tuple(names.index(d) for d in deps)))
        keys.append(
            Mark(
                value,
                ". ".join(steps),
                tuple(steps[: n - 1] + [", ".join(steps[n - 1 :])]),
                alt,
                "Check the revised constraint.",
            )
        )
    chart = Diagram(topic, a, h) if figure else None
    question = Question(
        Intent(topic, tuple(names), "High", ()),
        context,
        MathematicalModel((Condition(context, "printed model"),), chart),
        Assessment(tuple(prompts), tuple(keys)),
    )
    validate_design(question)
    return question
