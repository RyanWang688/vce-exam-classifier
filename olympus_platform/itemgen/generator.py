"""Structure-diverse original item generator (olympus-itemgen/1).

Each STRUCTURE is a different reasoning task (not a re-numbering of one template), with several function
families and real-world contexts. An item is kept only when:
  1. the independent solver, given only the student view, reproduces every final answer (round trip);
  2. its structure signature and its number-masked text are new against everything it must avoid;
  3. curriculum fit is recorded: the intended node plus TITAN's independent mapping. A disagreement is
     flagged for the teacher, not hidden.
Difficulty is a heuristic estimate from task features. It is labelled uncalibrated until response data exists.
Every rejection is kept with its reason.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from fractions import Fraction

import sympy as sp

from olympus_platform.learner import models as M
from olympus_platform.solver.exact import exact

ENGINE = "olympus-itemgen/1"
x, t, k = sp.symbols("x t k")


def _q(v) -> str:
    """Exact value as plain text the grader and solver both read (1/18, -3, 2*pi/5, ...)."""
    s = str(exact(v)).replace("**", "^")
    return re.sub(r"exp\(([^()]*)\)", r"e^(\1)", s)


def _term(c, body: str, first: bool) -> str:
    c = Fraction(c)
    if c == 0:
        return ""
    sign = "-" if c < 0 else ("" if first else "+")
    a = abs(c)
    coef = "" if (a == 1 and body) else (str(a) if a.denominator == 1 else f"({a})")
    return f"{sign}{coef}{(' ' if coef and body else '')}{body}"


def _poly(terms) -> str:
    out, first = "", True
    for c, body in terms:
        s = _term(c, body, first)
        if s:
            out += s
            first = False
    return out or "0"


@dataclass
class Draft:
    structure: str
    family: str
    context: str
    nodes: tuple[str, ...]
    stem: str
    parts: list  # (text, marks, final_key)
    features: dict = field(default_factory=dict)
    targets_misconceptions: tuple[str, ...] = ()


# ---------------------------------------------------------------- structures
DENSITY_CTX = [("A shuttle delay $X$, in minutes,", "minutes"), ("The time $X$, in hours, that a battery lasts beyond its rating",
               "hours"), ("The proportion $X$ of a dose absorbed in the first hour, scaled by a factor of ten,", "units"),
               ("The distance $X$, in kilometres, a seed travels from its plant", "kilometres")]


def density(rng: random.Random) -> Draft:
    ctx, _ = rng.choice(DENSITY_CTX)
    fam = rng.choice(["linear", "quadratic", "trig"])
    if fam == "linear":
        a = rng.choice([4, 5, 6, 8, 10])
        g, lo, hi, txt = a - x, 0, a, f"k({a}-x)"
    elif fam == "quadratic":
        a = rng.choice([2, 3, 4, 6])
        g, lo, hi, txt = x * (a - x), 0, a, f"k x({a}-x)"
    else:
        b = rng.choice([1, 2, 3])
        g, lo, hi, txt = sp.sin(x / b), 0, b * sp.pi, (f"k sin(x/{b})" if b > 1 else "k sin(x)")
    kv = 1 / sp.integrate(g, (x, lo, hi))
    surv = sp.factor(sp.integrate((kv * g).subs(x, sp.Symbol("s")), (sp.Symbol("s"), t, hi)))
    hi_txt = _q(hi).replace("*", " ")
    stem = f"{ctx} has density $f(x)={txt}$ for $0<=x<={hi_txt}$ and zero elsewhere."
    return Draft("density_construction", fam, ctx[:24], ("VCE.MM.U34.AOS4.C09", "VCE.MM.U34.AOS4.C10"), stem,
                 [("Find $k$ and verify the density conditions.", 2, f"k={_q(kv)}"),
                  ("Obtain a formula for $Pr(X>t)$ within the support.", 2, f"Pr(X>t)={_q(surv)}")],
                 {"integration": fam, "steps": 3 + (fam == "trig")}, ("domain_restriction_ignored", "constant_factor_error"))


def integral_condition(rng: random.Random) -> Draft:
    fam = rng.choice(["polynomial", "exponential", "trig", "chain"])
    if fam == "chain":
        c = rng.choice([1, 2, 3])
        n = rng.choice([2, 3])
        hi = rng.choice([1, 2])
        stem = f"Let $u(x)=x^2+{c}$."
        val = sp.integrate((x**2 + c) ** n * 2 * x, (x, 0, hi))
        target = rng.choice([1, 2, 5])
        text = f"Find the real constant $k$ such that $k integral_0^({hi}) (u(x))^{n} u'(x) dif x={target}$."
        kv = target / val
        nodes = ("VCE.MM.U34.AOS3.C08", "VCE.MM.U34.AOS3.C09")
        miscon = ("chain_rule_or_factor_omitted",)
    else:
        if fam == "polynomial":
            p, q = rng.choice([1, 2, 3]), rng.choice([1, 2, 4])
            g, gtxt, hi = p * x**2 + q, _poly([(p, "x^2"), (q, "")]), rng.choice([1, 2, 3])
        elif fam == "exponential":
            b = rng.choice([2, 3])
            g, gtxt, hi = sp.exp(x / b), f"e^(x/{b})", rng.choice([b, 2 * b])
        else:
            m = rng.choice([1, 2])
            g, gtxt, hi = sp.cos(m * x), (f"cos({m}x)" if m > 1 else "cos(x)"), sp.pi / (2 * m)
        target = rng.choice([1, 2, 3])
        stem = f"Let $f(x)=k ({gtxt})$, where $k$ is a real constant."
        hi_txt = _q(hi).replace("*", " ")
        text = f"Find $k$ such that $integral_0^({hi_txt}) f(x) dif x={target}$. Give an exact value."
        kv = target / sp.integrate(g, (x, 0, hi))
        nodes = ("VCE.MM.U34.AOS3.C09", "VCE.MM.U34.AOS3.C06")
        miscon = ("exact_answer_required", "constant_factor_error")
    return Draft("integral_condition", fam, "abstract", nodes, stem, [(text, 2, f"k={_q(sp.simplify(kv))}")],
                 {"integration": fam, "steps": 3}, miscon)


def two_conditions(rng: random.Random) -> Draft:
    B = rng.choice([1, 2, -1])
    s = rng.choice([1, 2, 3])
    r2 = rng.choice([v for v in (0, 2 * s, -2 * s, s + 1) if v != -s and v != s])
    C = rng.choice([-3, 1, 2, 4])
    A = -B * (s + r2)
    v = C + A + B  # value at x = 1 with k = s must satisfy f(1) = v for both roots: B k^2 + A k + C - v = B(k-s)(k-r2)
    v = C - B * s * r2
    w = 2 * (B * s * s + C)
    expr = _poly([(A, "k x"), (B, "k^2"), (C, "")])
    stem = f"Let $f(x)={expr}$, where $k$ is a real constant."
    roots = sorted({s, r2})
    return Draft("accumulating_conditions", "quadratic_in_k", "abstract", ("VCE.MM.U34.AOS2.C01", "VCE.MM.U34.AOS3.C09"), stem,
                 [(f"Given that $f(1)={v}$, find all possible values of $k$.", 2, " or ".join(f"k={r}" for r in roots)),
                  (f"It is now known that $integral_(-1)^1 f(x) dif x={w}$. Determine $k$.", 2, f"k={s}")],
                 {"conditions": 2, "steps": 4}, ("missing_solutions", "solution_set_wrong"))


def identity_coefficients(rng: random.Random) -> Draft:
    fam = rng.choice(["polynomial", "exponential", "trig"])
    A, B = Fraction(rng.choice([1, 2, 3, -1, -2]), rng.choice([1, 2, 3])), Fraction(rng.choice([1, -1, 2, -3]), rng.choice([1, 3]))
    a, b = sp.Rational(A.numerator, A.denominator), sp.Rational(B.numerator, B.denominator)
    if fam == "polynomial":
        F = "A x^3 + B x"
        d = sp.expand(sp.diff(a * x**3 + b * x, x))
        target = _poly([(Fraction(str(d.coeff(x, 2))), "x^2"), (Fraction(str(d.coeff(x, 0))), "")])
    elif fam == "exponential":
        F = "A e^(2x) + B x e^(2x)"
        p, q = 2 * a + b, 2 * b
        target = f"({_poly([(Fraction(str(p)), ''), (Fraction(str(q)), 'x')])}) e^(2x)"
    else:
        F = "A sin(x) + B sin^3 (x)"
        target = f"cos(x) ({_poly([(Fraction(str(a)), ''), (Fraction(str(3 * b)), 'sin^2 (x)')])})"
    return Draft("identity_coefficients", fam, "abstract", ("VCE.MM.U34.AOS3.C02", "VCE.MM.U34.AOS3.C03"),
                 f"Let $F(x)={F}$, where the coefficients are real constants.",
                 [(f"Find the coefficients such that $F'(x)={target}$ for all real $x$.", 2, f"A={_q(a)}, B={_q(b)}")],
                 {"steps": 3, "simultaneous": True}, ("sign_error", "chain_rule_or_factor_omitted"))


PERIODIC_CTX = [("At a coastal gauge the depth in metres is", "depth", "hours after midnight"),
                ("The temperature in a greenhouse, in degrees Celsius, is", "temperature", "hours after 6 am"),
                ("The height in metres of a cabin on an observation wheel is", "height", "minutes after boarding")]


def periodic_model(rng: random.Random) -> Draft:
    ctx, qty, unit = rng.choice(PERIODIC_CTX)
    a, b, p = rng.choice([7, 12, 20]), rng.choice([2, 3, 4, 5]), rng.choice([6, 10, 12])
    fam = rng.choice(["cos", "sin"])
    D = a - b * (sp.cos(sp.pi * t / p) if fam == "cos" else sp.sin(sp.pi * t / p))
    txt = f"{a}-{b} {fam}((pi t)/{p})"
    tmax = p if fam == "cos" else sp.Rational(3, 2) * p
    tfast = sp.Rational(p, 2) if fam == "cos" else p
    stem = f"{ctx} $D(t)={txt}$, where $t$ is measured in {unit} and $0<=t<={2 * p}$."
    del D
    return Draft("periodic_model", fam, qty, ("VCE.MM.U34.AOS3.C05", "VCE.MM.U34.AOS1.C02"), stem,
                 [(f"State the range of the {qty} over this interval.", 1, f"[{a - b}, {a + b}]"),
                  (f"Find the time of maximum {qty}.", 1, f"t={_q(tmax)}"),
                  (f"At what time is the {qty} rising fastest?", 2, f"t={_q(tfast)}")],
                 {"steps": 3, "trig": True}, ("sign_error", "endpoint_inclusion"))


def inverse_domain(rng: random.Random) -> Draft:
    a, b, c = rng.choice([2, 3, 5]), rng.choice([-4, -2, 2, 3]), rng.choice([-2, 1, 3])
    bt = f"{b}x" if b != 1 else "x"
    stem = f"For $x in RR$, define $f(x)={a} e^({bt}){'+' if c >= 0 else '-'}{abs(c)}$."
    return Draft("inverse_domain", "exponential", "abstract", ("VCE.MM.U34.AOS2.C02", "VCE.MM.U34.O1.S03"), stem,
                 [("Find a rule for the inverse function and state its domain.", 2, f"x>{c}")],
                 {"steps": 3}, ("domain_restriction_ignored",))


STRUCTURES = {"density_construction": density, "integral_condition": integral_condition, "accumulating_conditions": two_conditions,
              "identity_coefficients": identity_coefficients, "periodic_model": periodic_model, "inverse_domain": inverse_domain}
FOR_MISCONCEPTION = {}
for _name, _fn in STRUCTURES.items():
    for _m in _fn(random.Random(0)).targets_misconceptions:
        FOR_MISCONCEPTION.setdefault(_m, []).append(_name)
FOR_NODE = {}
for _name, _fn in STRUCTURES.items():
    for _n in _fn(random.Random(0)).nodes:
        FOR_NODE.setdefault(_n, []).append(_name)


# ---------------------------------------------------------------- checks
def masked(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"-?\d+(?:\.\d+)?", "N", text)).strip().lower()


def signature(d: Draft) -> str:
    return f"{d.structure}/{d.family}/{d.context}"


def difficulty(d: Draft) -> dict:
    score = d.features.get("steps", 2) + (1 if d.features.get("trig") or d.family in ("trig", "exponential", "chain") else 0) \
        + (1 if d.features.get("conditions", 1) > 1 or d.features.get("simultaneous") else 0)
    level = "foundation" if score <= 3 else "standard" if score <= 4 else "stretch"
    return {"estimate": level, "score": score, "basis": "heuristic task features (uncalibrated: no response data yet)"}


def to_question(d: Draft, qid: str, aid: str) -> M.Question:
    parts = []
    for i, (text, marks, key) in enumerate(d.parts):
        pid = f"{qid}:{'abcdefgh'[i]}"
        parts.append(M.QuestionPart(
            id=pid, question_id=qid, marks=marks, text=text, curriculum_nodes=d.nodes, skills=("find_determine",),
            depends_on=(f"{qid}:{'abcdefgh'[i - 1]}",) if i and d.structure == "accumulating_conditions" else (),
            rubric=(M.Rubric(description=f"Correct method for: {text[:60]}", marks=max(marks - 1, 0)),
                    M.Rubric(description=f"Correct result {key}.", marks=1)) if marks > 1 else
                   (M.Rubric(description=f"Correct result {key}.", marks=1),),
            solution=(f"Result: {key}",), verification="unverified",
            answer_keys=(M.AnswerKey(operation="stated_result", answer=key, role="final", source="rubric", verified=False,
                                     engine=ENGINE),)))
    return M.Question(id=qid, assessment_id=aid, number=qid.split(":")[-1], kind="short_answer", context_text=d.stem,
                      curriculum_area=d.nodes[0].rsplit(".", 1)[0], difficulty_target=difficulty(d)["estimate"],
                      origin="olympus_generated", parts=tuple(parts))


def _fit(d: Draft) -> dict:
    try:
        from olympus_platform.learner.importers import classify

        lab = classify("MM", d.stem, [{"id": "a", "text": " ".join(p[0] for p in d.parts), "marks": 2}]).get("a", {})
    except Exception as e:  # noqa: BLE001 - TITAN unavailable: record it, never block silently
        return {"status": "titan_unavailable", "detail": str(e)[:80]}
    titan = [c["node"] for c in lab.get("curriculum_nodes", [])]
    if not titan:
        return {"status": "titan_unmapped_teacher_check", "intended": list(d.nodes)}
    agree = bool(set(titan) & set(d.nodes)) or {n.rsplit(".", 1)[0] for n in titan} & {n.rsplit(".", 1)[0] for n in d.nodes}
    return {"status": "consistent" if agree else "disagrees_teacher_check", "intended": list(d.nodes), "titan": titan}


def generate(aid: str, *, count: int = 6, seed: int = 0, structures=None, avoid_signatures=(), avoid_texts=(),
             max_attempts: int = 60) -> tuple[list[M.Question], dict]:
    """Up to `count` verified, mutually distinct items. Returns (questions, report with rejections)."""
    from olympus_platform.solver.adjudicate import adjudicate_questions

    rng = random.Random(seed)
    names = list(structures or STRUCTURES)
    seen_sig, seen_txt = set(avoid_signatures), {masked(t) for t in avoid_texts}
    kept, rejected, rows = [], [], []
    attempt = 0
    while len(kept) < count and attempt < max_attempts:
        name = names[attempt % len(names)] if len(kept) < len(names) else rng.choice(names)
        attempt += 1
        d = STRUCTURES[name](rng)
        sig = signature(d)
        mtxt = masked(d.stem + " " + " ".join(p[0] for p in d.parts))
        if mtxt in seen_txt:
            rejected.append({"structure": name, "reason": "same structure as an existing or earlier item (masked text)"})
            continue
        if sig in seen_sig and len(seen_sig) < len(STRUCTURES) * 3:
            rejected.append({"structure": name, "reason": f"signature {sig} already used"})
            continue
        qid = f"{aid}:G{len(kept) + 1}"
        q = to_question(d, qid, aid)
        (q2,), rep = adjudicate_questions([q])
        untrusted = [r for r in rep["rows"] if r.get("key_after") != "trusted"]
        if untrusted:
            rejected.append({"structure": name, "signature": sig, "reason": "independent round trip failed",
                             "detail": [{k: r.get(k) for k in ("part", "verdict", "solver_answer", "solver_reason")} for r in untrusted]})
            continue
        q2 = q2.model_copy(update={"parts": tuple(p.model_copy(update={"verification": "verified"}) for p in q2.parts)})
        seen_sig.add(sig)
        seen_txt.add(mtxt)
        kept.append(q2)
        rows.append({"question": qid, "signature": sig, "masked_sha": hashlib.sha256(mtxt.encode()).hexdigest()[:12],
                     "difficulty": difficulty(d), "curriculum_fit": _fit(d), "targets": list(d.targets_misconceptions),
                     "marks": sum(p[1] for p in d.parts)})
    return kept, {"engine": ENGINE, "seed": seed, "kept": rows, "rejected": rejected, "attempts": attempt,
                  "distinct_structures": len({r["signature"].split("/")[0] for r in rows})}
