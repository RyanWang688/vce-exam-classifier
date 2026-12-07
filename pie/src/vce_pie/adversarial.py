"""Frozen synthetic edits to the final student copy, protocol A1."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Alteration:
    category: str
    task: str
    seed: int
    original: str
    edited: str

    def apply(self, text):
        if text.count(self.original) != 1:
            raise ValueError(f"Frozen challenge drift: {self.category} / {self.task} / {self.seed}")
        return text.replace(self.original, self.edited, 1)


A1 = (
    Alteration("number", "factor", 0, "x^2+4*x+3", "x^2+5*x+3"),
    Alteration("number", "evaluate", 24, "x = 1.", "x = 2."),
    Alteration("number", "line-system", 12, "-1*x+6", "-1*x+7"),
    Alteration("number", "initial", 88, "F(0) = 5.", "F(0) = 6."),
    Alteration("number, same answer", "axis", 52, "(x+0)^2+4", "(x+0)^2+5"),
    Alteration("omission", "range", 48, "Domain of x: [1, 6].\n", ""),
    Alteration("omission", "compose", 40, "Let g(x) = 2*x+2.\n", ""),
    Alteration("omission", "binomial-point", 100, " independent", ""),
    Alteration("omission", "initial", 88, " and F(0) = 5", ""),
    Alteration("omission", "derivative", 56, "Find f'(x).", ""),
    Alteration("domain", "inverse", 44, "[-1, 4]", "[-4, 4]"),
    Alteration("domain", "stationary", 68, "[-4, 4]", "[-3, 4]"),
    Alteration("domain", "maximum", 72, "[-2, 1]", "[0, 1]"),
    Alteration("domain", "intersection", 32, "[0, 5]", "[-3, 5]"),
    Alteration("domain", "integral", 76, "[1, 8]", "[1, 9]"),
    Alteration("probability boundary", "binomial-tail", 104, "X >= 5", "X >= 4"),
    Alteration("probability boundary", "binomial-window", 108, "1 <= X", "0 <= X"),
    Alteration("probability boundary", "binomial-window", 108, "X <= 3", "X <= 5"),
    Alteration("probability boundary", "binomial-conditional", 120, "given X >= 1", "given X >= 2"),
    Alteration("probability boundary", "binomial-tail", 104, "X >= 5", "X = 5"),
    Alteration("unit", "unit-rate", 92, "Input unit: h.", "Input unit: min."),
    Alteration("unit", "unit-rate", 92, "Output unit: L.", "Output unit: mL."),
    Alteration("unit", "unit-rate", 92, "in L/h.", "in L/min."),
    Alteration("unit", "unit-rate", 92, "in L/h.", "in h/L."),
    Alteration("unit", "unit-rate", 92, "Input unit: h. Output unit: L.\n", ""),
    Alteration("multipart", "tangent-parts", 96, "part (a)", "part (c)"),
    Alteration("multipart", "tangent-parts", 96, "x = 3.", "x = 4."),
    Alteration("multipart", "tangent-parts", 96, "(a) Find", "(c) Find"),
    Alteration("multipart", "tangent-parts", 96, "\n(b) Using the gradient from part (a), find the y-intercept of that tangent.", ""),
    Alteration("multipart", "tangent-parts", 96, "gradient from part (a)", "intercept from part (a)"),
)
