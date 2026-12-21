"""Frozen synthetic edits to the final student copy, protocol A1."""

from dataclasses import dataclass

from .question_language import question_digest


@dataclass(frozen=True)
class Alteration:
    category: str
    task: str
    seed: int
    original: str
    edited: str

    def apply(self, text):
        if question_digest(text) != A1_BASE_DIGESTS[self.seed] or text.count(self.original) != 1:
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


A1_BASE_DIGESTS = {
    0: '1d13cfa8dd437f461b0e7323a66bed7b2d7cb93058a33c16fd7c955f3eaf3e80',
    12: '3c9779f55007eaf95382e0d4e76663e2b8142ef718d018b4d40cad74573a0de2',
    24: '471578afd6bdda3cdf7e9cef16c311201ebc8e913688b2751731f32fc4a144b1',
    32: '8ac5d853d7b2a745453c7cef4f33241729437fb88839924bbe11818cf7cc322e',
    40: 'edfbd9c55dd7d3daf3d02db333fff62232873073d61887fad41c16a47f3d08b0',
    44: 'a69771e2c295c2c6322cbb5faf214692bb5c4754930b1f343bc81b5ca4808f56',
    48: '9fd085b6779587d3afc8a854aaa1a91973775bd7ffb033b58a33b557df53cf55',
    52: 'a6dbbf87ea66d96defd388df3dd0dba87de6508fd9d7da33f840059a8928e201',
    56: '2ab6d869f68c63434672c5e9894b80d23ff5104303c559de4177c352fcb6bb7d',
    68: '6a70c4e9dee1854d04fd3acbdb7aee41382dce73186ba2def9d175a40169cf2b',
    72: '12fc592875ceb4c5f2b992b2c801f528cb48878d4357791a1fe95913d521a581',
    76: '331328104c4fec42634ba9a93879cd33b9342b5804bb93ba37f7eb4d31e1a12a',
    88: 'e8e5a66391bb7e5e5abac0186a03d316d032997fc0a4fa46db6b23b5c2354a57',
    92: '54c8f9cd370f5e3d84941ca0deded40eab26f1eeddcbb555ca008eb43b1bf1d6',
    96: 'e34f8d0d95efb2b8da3f2ec3c5b4330f17a5b66dc4479fc60de614807d88ac9f',
    100: '6c738900090106014710cdc1ff6359d9c39eef24b6dda401e2b02e5950210b6d',
    104: '3c8d2d53b67069a0901314e603fa1c7335046c676583af2cdc942d9bffcdd534',
    108: '90f159afa1f80f62bfabf332a1b45472b86c85dc0199a6864366a41971fd3887',
    120: '2efd1e1ddf19ee0deea3916b5c43d1ff92e5efadbb1e1bacec581a7369772d8a',
}
