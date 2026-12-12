"""Construct two-stage transport laws backwards from an interior design constraint."""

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
from .examiner_mechanisms import query


@dataclass(frozen=True)
class Profile:
    duration: int
    height: int
    power: int
    falling: bool

    def value(self, x):
        z = (x / self.duration) ** self.power
        return self.height * (2 - z if self.falling else z)


def design(seed, parts=5, marks=12, height=None, goal=None, power=None, figure=True):
    if parts not in (4, 5, 6) or not 2 * parts - 1 <= marks <= 3 * parts - 2:
        raise ValueError("Choose 4-6 parts with 2n-1 to 3n-2 marks.")
    rng = Random(seed)
    mechanism = query("Exam 2 / B", "piecewise", "accumulation", True)[0]
    if mechanism.chain.index("calibration") >= mechanism.chain.index("accumulation"):
        raise ValueError("No reviewed calibration route")
    goal = goal or rng.choice(["capacity", "reserve", "excess"])
    sign = 1 if goal == "reserve" else -1
    p, q = power or rng.choice([2, 3]), rng.choice([1, 2, 3])
    T, L = rng.choice([3, 4, 6]), rng.choice([4, 6, 8])
    h = rng.choice([12, 16, 24]) if height is None else height
    if (
        not 4 <= h <= 60
        or p not in (2, 3)
        or goal not in ("capacity", "reserve", "excess")
    ):
        raise ValueError("Unsupported profile constraints")
    falling = rng.choice([True, False])
    chart = Profile(T, h, p, falling)
    # Choose a feasible switch, then derive the pump rate and observation.
    root = rng.choice([F(L, 2), F(L, 4), F(3 * L, 4)])
    k = F(sign * h, 2 * L**q)
    drain = h + k * root**q
    a = F(h * T, p + 1)
    if falling:
        a = 2 * h * T - a
    b = h * L + k * F(L ** (q + 1), q + 1)
    delta = (h - drain) * root + k * root ** (q + 1) / (q + 1)
    spill = delta if goal == "excess" else 0
    if sign < 0 and a + b - spill < drain * L:
        return design(seed + 1, parts, marks, h, goal, p, figure)
    site, unit, time = rng.choice(
        [
            ("A nursery stores rainwater", "litres", "minute"),
            ("A quarry collects runoff", "kilolitres", "hour"),
            ("A factory recovers coolant", "litres", "second"),
        ]
    )
    law = f"2 - (t/T)^{p}" if falling else f"(t/T)^{p}"
    context = (
        f"{site} in a tank. The graph shows the first stage of inflow in {unit} per {time}. "
        f"Time t is in {time}s. The right endpoint is (T, H). "
        f"For 0 <= t <= T the rate is H[{law}]. "
        f"For the next {L} {time}s it is H + k u^{q}, where u = t - T. "
        "There is no loss or outflow during this trial."
    )
    if not figure:
        context = context.replace(
            "The graph shows the first stage of inflow", "Inflow is measured"
        ).replace(
            "The right endpoint is (T, H).",
            f"The initial stage lasts T = {T} {time}s and its final rate is H = {h}.",
        )
        chart = None
    rows = []

    def add(name, text, result, steps, alt, uses):
        rows.append((name, text, result, steps, alt, uses))

    add(
        "calibrate",
        "Find T and H." if figure else "Find the rate halfway through stage one.",
        f"{T}, {h}"
        if figure
        else str(F(h * (2 ** (p + 1) - 1 if falling else 1), 2**p)),
        ["Read the terminal abscissa", "Read its ordinate"]
        if figure
        else ["Set t = T/2", "Evaluate the rate"],
        "Project the endpoint onto both scales."
        if figure
        else "Use the fraction of elapsed stage time.",
        (),
    )
    add(
        "accumulate",
        f"How many {unit} enter in stage one?",
        a,
        [
            "Use area under the rate",
            f"Power term contributes HT/{p + 1} in magnitude",
            "Evaluate with units",
        ],
        "Scale time to [0,1] and multiply the mean rate by T.",
        (0,) if figure else (),
    )
    add(
        "inverse",
        f"The entire trial admits {a + b} {unit}. Determine k.",
        k,
        [
            f"Subtract stage one to get {b}",
            f"Set {h * L} + k({L}^{q + 1})/{q + 1} equal to this",
            "Solve for k",
        ],
        "Integrate just the departure from a constant inflow H.",
        (0, 1),
    )
    revision = (
        f"On a repeat run a pump removes {drain} {unit} per {time} throughout stage two only. "
        "Inflow is unchanged. Assume sufficient stock and space until the final part. "
    )
    if parts == 6:
        add(
            "net",
            revision + "Give the net rate in stage two as a function of u.",
            f"{h - drain} + ({k})u^{q}",
            ["Subtract the pump rate", "Substitute k", f"Restrict u to [0,{L}]"],
            "Differentiate cumulative inflow less pumped volume.",
            (2,),
        )
        revision = ""
    if parts >= 5:
        add(
            "switch",
            revision
            + "At what elapsed time t strictly inside stage two does the stored volume change direction?",
            T + root,
            [
                "Equate inflow and outflow",
                f"Only u = {root} is feasible",
                "Add T to obtain t",
            ],
            "Invert the monotone inflow on the stage-two interval.",
            (len(rows) - 1,),
        )
        revision = ""
    if goal == "reserve":
        target = "If stock can be adjusted at the switch, what minimum volume must be present at the start of stage two to sustain pumping without a shortfall?"
        result = -delta
        finish = "Offset the largest deficit"
    elif goal == "capacity":
        target = "If initially empty at t = 0, what minimum tank capacity prevents overflow throughout?"
        result = a + delta
        finish = "Add the first-stage volume"
    else:
        target = f"The tank starts empty and holds {a} {unit}. How much spills over the whole run?"
        result = delta
        finish = "Count only positive net inflow while full"
    add(
        goal,
        revision + target + " Justify your decision.",
        result,
        [
            f"Net rate changes from {'negative to positive' if sign > 0 else 'positive to negative'} at u = {root}",
            f"Integrate the net rate from 0 to {root} to obtain {delta}",
            f"{finish} ({unit})",
        ],
        f"Use the area between the pump line and inflow, |H - pump rate| times {root} times {q}/{q + 1}.",
        (len(rows) - 1,) if goal == "reserve" else (1, len(rows) - 1),
    )
    weights = [1] + [2] * (parts - 2) + [2]
    for i in range(marks - sum(weights)):
        weights[-1 - i] += 1
    prompts, keys = [], []
    for (name, text, result, steps, alt, uses), n in zip(rows, weights, strict=True):
        prompts.append(Prompt(text, n, name, uses))
        scheme = tuple(steps[: n - 1] + [", ".join(steps[n - 1 :])])
        keys.append(
            Mark(
                result,
                ". ".join(steps),
                scheme,
                alt,
                "Check elapsed versus local time.",
            )
        )
    question = Question(
        Intent("transport", ("piecewise", "integral", goal), "High", (mechanism.code,)),
        context,
        MathematicalModel((Condition(context, "printed law"),), chart),
        Assessment(tuple(prompts), tuple(keys)),
    )
    validate_design(question)
    return question
