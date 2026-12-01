"""Adversarial tests for the formula scorer: equivalent spellings must match, real mathematical changes must not.
Run: python -I tools/mathocr/test_scorer.py   (exit code 1 on any failure)"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_formulas import score, SCORER_VERSION

SAME = [  # (reference, prediction): equivalent spellings -> norm_exact and not severe
    (r"\frac{a}{b}", r"\cfrac{a}{b}"),
    (r"\frac{a}{b}", r"\dfrac { a } { b }"),
    (r"(x+1)", r"\left( x + 1 \right)"),
    (r"\int_{0}^{2}f(x)dx", r"\underset{0}{\overset{2}{\int}} f ( x ) d x"),
    (r"\int_{0}^{2}f(x)dx", r"\int^{2}_{0}f(x)dx"),
    (r"\int_{0}^{2}f(x)dx", r"\int_0^2 f(x)\,dx"),
    (r"x^{2}", r"x^2"),
    (r"\begin{bmatrix}1&2\\3&4\end{bmatrix}", r"\left[ \begin{matrix} 1 & 2 \\ 3 & 4 \\ \end{matrix} \right]"),
    (r"\left|x\right|", r"\bigg| x \bigg|"),
    (r"\mathrm{f}(x)", r"f(x)"),
    (r"a+b", r"\begin{aligned} a + b \end{aligned}"),
    # v2.1: pure grouping braces carry no meaning
    (r"\begin{bmatrix}0.5\\0.5\end{bmatrix}", r"\begin{bmatrix}{0.5}\\{0.5}\end{bmatrix}"),
    (r"\frac{2ab}{a^{2}-b^{2}}", r"\frac{2ab}{{a^{2}-b^{2}}}"),
    (r"a+b", r"{a+b}"),
    # v2.2 (scan oracle set): nested font wrappers, function names, synonyms, primes, unbraced arguments
    (r"2xe^{2x}", r"\boldsymbol { 2 x e ^ { 2 x } }"),
    (r"(x^{2}+1)", r"( \pmb { x } ^ { 2 } + 1 )"),
    (r"-2x\sin x", r"\mathrm { - 2 x } \operatorname { s i n } \, \mathrm { \bf x }"),
    (r"\log_{e}5", r"{ \operatorname { l o g } } _ { \mathrm { e } } 5"),
    (r"f:R\to R", r"f \! : \! R \! \rightarrow \! R"),
    (r"g'(x)", r"g ^ { \prime } ( x )"),
    (r"f''(x)", r"f ^ { \prime \prime } ( x )"),
    (r"\frac{2}{5}", r"\frac 2 5"),
    (r"\sqrt{x}", r"\sqrt x"),
    (r"x\cos x", r"x \mathrm { c o s ~ } x"),
]
DIFFERENT = [  # (reference, prediction, must_be_severe): real changes -> not norm_exact
    (r"\int_{0}^{2}f(x)dx", r"\int_{2}^{0}f(x)dx", True),           # swapped limits
    (r"\int_{-3}^{1}f(x)dx", r"\int_{3}^{1}f(x)dx", True),          # lost minus in a limit
    (r"-\frac{2ab}{a^{2}+b^{2}}", r"\frac{2ab}{a^{2}+b^{2}}", True),  # lost leading minus
    (r"\frac{1}{2}", r"\frac{2}{1}", True),                          # numerator / denominator swapped
    (r"\begin{bmatrix}1&2\\3&4\end{bmatrix}", r"\begin{bmatrix}1&3\\2&4\end{bmatrix}", True),  # transposed matrix
    (r"\begin{bmatrix}1&2\\3&4\end{bmatrix}", r"\begin{bmatrix}1&2&3&4\end{bmatrix}", False),  # rows lost: structure, digits same order
    (r"(a+b)^{2}", r"a+b^{2}", False),                               # bracket scope lost: same digits/operators
    (r"x\in R", r"x=R", True),                                       # relation changed
    (r"\sqrt{x+1}", r"\sqrt{x}+1", False),                           # radical scope changed
    (r"\int_{0}^{2}[g(x)-f(x)]dx", r"2\int_{0}[g(x)-f(x)]dx", True),  # upper limit detached (order of digits changes)
    (r"k\in Z", r"k\in R", False),                                   # different set: not norm_exact, not an operator change
    (r"x^{a+b}", r"x^{a}+b", False),                                # script scope (argument braces are meaningful)
    (r"\frac{a+b}{c}", r"a+\frac{b}{c}", False),                   # fraction scope
    # v2.2 equivalences must not swallow real differences
    (r"\overline{z}", r"z", False),                                  # conjugate / vinculum is meaningful
    (r"\sqrt{x^{4}+9}", r"\sqrt{\overline{x^{4}+9}}", False),        # overline under a radical is not dropped
    (r"g'(x)", r"g(x)", False),                                      # lost prime
    (r"f''(x)", r"f'(x)", False),                                    # second vs first derivative
    (r"f:R\to R", r"f:R=R", True),                                   # arrow is not equality
    (r"\frac{2}{5}", r"\frac{25}{}", False),                         # wrong split: structure error (digit order kept)
    (r"\sin x", r"\cos x", False),                                   # different function
    (r"\sqrt{x+1}", r"\sqrt x+1", False),                            # single-token radical argument is only x
]

failures = []
for ref, pred in SAME:
    s = score(ref, pred)
    if not s["norm_exact"] or s["severe"]:
        failures.append(f"SAME failed: {ref!r} vs {pred!r} -> {s}")
for ref, pred, sev in DIFFERENT:
    s = score(ref, pred)
    if s["norm_exact"]:
        failures.append(f"DIFFERENT judged equal: {ref!r} vs {pred!r}")
    if sev and not s["severe"]:
        failures.append(f"DIFFERENT should be severe: {ref!r} vs {pred!r} -> {s}")
if score(r"x", "")["local_failure"] is not True:
    failures.append("empty prediction must be a local failure")
print(f"scorer {SCORER_VERSION}: {len(SAME) + len(DIFFERENT) + 1} adversarial cases, {len(failures)} failures")
for f in failures:
    print("  ", f)
sys.exit(1 if failures else 0)
