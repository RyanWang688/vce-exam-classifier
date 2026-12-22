"""AI-authored original items with mathematical and independent verification (olympus-authoring/1).

Flow for one item request (a blueprint slot):
  1. author      — a model designs the mathematics: hidden definitions, assertions, student text, parts, answers,
                   worked solutions and rubric (ITEM_SCHEMA). TITAN supplies curriculum nodes and the blueprint.
  2. verify      — the CAS checks every assertion and recomputes every answer that has a `check`; the grader must
                   read every answer key; marks and MC structure are checked (NEXUS-style author-side verification).
  3. solve       — a different model sees only the student view and answers every part (no answers, no definitions).
  4. review      — an independent model reviews curriculum fit, technology fit, context and unit consistency,
                   ambiguity, answer leakage, MC uniqueness, difficulty and time.
  5. revise      — failures go back to the author with the concrete findings (at most `max_revisions` times).
Every attempt, including rejected ones, is appended to attempts.jsonl with its reasons and cost.
An item is ACCEPTED only when verification passes, the independent solver agrees on every auto-checkable part and
the reviewer accepts. Statement/proof parts are never auto-certified: they are marked for teacher review.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import sympy as sp

from olympus_platform.authoring import safe_math as SM
from olympus_platform.authoring.schema import ITEM_SCHEMA, REVIEW_SCHEMA, SOLVE_SCHEMA
from olympus_platform.gateway.tasks import SchemaError, run_task

ENGINE = "olympus-authoring/1"
PROMPT_VERSION = "author-v1"

TYPST_NOTES = """Write every piece of student-visible mathematics inside $...$ using Typst math syntax, e.g.
$f(x) = 3 e^(-x/2) + 1$, $frac(2, 3)$ or $2/3$, $sqrt(x+1)$, $log_e (x)$, $sin(pi t / 6)$, $integral_0^2 f(x) dif x$,
$f'(x)$, $x^2$, $Pr(X > 2)$, $mu$, $sigma$, $<=$, $>=$, $!=$, $RR$, $[0, 2 pi]$, $(a, b)$, $abs(x)$, $infinity$.
Never use LaTeX backslashes. Text outside $...$ is plain prose."""

AUTHOR_SYSTEM = f"""You are a senior VCE Mathematical Methods (Units 3&4) examiner who writes ORIGINAL examination questions.
Design the mathematics yourself: choose the mathematical objects, the constraints and a reasoning path; do not
re-skin a familiar textbook template. Every question must sit inside the current VCAA Study Design for
Mathematical Methods Units 3&4 and match the requested technology condition, marks and difficulty.

Return ONE JSON object in the required schema.
- In every SymPy field use only SymPy syntax and the helpers max, min, round, sorted (no list comprehensions,
  no lambda, no strings). For sums use Sum(binomial(20, k)*p**k*(1-p)**(20-k), (k, 0, 3)).doit(); for binomial
  or normal probabilities you may also use the closed form with erf. Do not name a definition after a SymPy function or constant (E, N, S, I, pi are taken).
- `definitions`: the hidden mathematical objects (SymPy syntax, e.g. "3*exp(-x/2)+1"), each with its variable
  ("" for a constant). Use only SymPy functions such as exp, log, sin, cos, tan, sqrt, Piecewise, Rational, pi.
- `assertions`: SymPy claims that must hold for the question to be well posed, e.g.
  "Eq(integrate(p(x), (x, 0, 4)), 1)" or "Eq(f(2), 7)". Use the defined names as functions.
- `parts[].answer_sympy`: the exact answer in SymPy syntax (numbers exact unless the question asks for decimals;
  intervals as Interval(a, b) / Interval.open(a, b) / Union(...); sets as FiniteSet(...); coordinates as Tuple(x, y);
  equations as Eq(y, ...); "" only for statement/show-that parts).
- `parts[].answer_display`: the same answer written the way a student would write the final line in plain text,
  e.g. "[3, 11]", "x > 2", "t = 6", "(2, 5)", "y = 3x - 4", "2*pi/3", "0.1587".
- `parts[].check`: a SymPy expression over the definitions that recomputes the answer, e.g. "diff(f(x), x).subs(x, 2)"
  or "solve(Eq(diff(V(x), x), 0), x)[0]"; "" when no recomputation is possible.
- worked_solution lines and rubric criteria are for teachers (Typst math allowed). Rubric marks must sum to the
  part marks and follow VCE practice (method marks M, answer marks A).
- Multiple choice: kind "multiple_choice", exactly five options A–E in `options` (Typst text), a single correct
  option letter, one part (label "a", marks 1) whose answer_sympy is the correct value, and one designed
  misconception per distractor.
- Each part asks for exactly ONE result (one value, expression, interval, set, equation or coordinate pair). If a VCE
  part would ask for two things (e.g. a rule and its domain), make them two parts.
- Every part that builds on an earlier part must restate what it uses (e.g. "For the value of k found in part a, ...")
  and list that part in depends_on.
- All information a student needs must be in the text; any figure is supportive (it is drawn from your definitions).
- Contexts must be realistic and internally consistent: units, ranges, probabilities in [0, 1], times positive.
- Technology-free questions must have hand-workable numbers.
{TYPST_NOTES}"""


@dataclass
class Slot:
    """One blueprint slot (what TITAN's blueprint asks for)."""
    id: str
    kind: str  # extended_response | short_answer | multiple_choice
    marks: int
    technology: str  # free | cas
    nodes: list[str]
    difficulty: str  # foundation | standard | discriminating
    emphasis: str = ""  # e.g. "parameter analysis", "modelling from a context"
    context_hint: str = ""
    avoid: list[str] = field(default_factory=list)  # structure summaries already used


def student_view(item: dict) -> str:
    lines = [item["stem"]]
    fig = item.get("figure") or {}
    if fig.get("show"):
        lines.append(f"[Figure: graph of {', '.join(fig['functions'])} for {fig['x_min']} to {fig['x_max']}. Caption: {fig['caption']}]")
    if item["kind"] == "multiple_choice":
        lines += [f"{chr(65 + i)}. {o}" for i, o in enumerate(item.get("options", []))]
    else:
        for p in item["parts"]:
            lines.append(f"({p['label']}) {p['text']}  [{p['marks']} mark{'s' if p['marks'] != 1 else ''}]")
    return "\n".join(lines)


def slot_prompt(slot: Slot, nodes_text: dict[str, str]) -> str:
    want = "\n".join(f"- {n}: {nodes_text.get(n, '')}" for n in slot.nodes)
    avoid = "\n".join(f"- {a}" for a in slot.avoid) or "- (none yet)"
    return f"""Write one original {slot.kind.replace('_', ' ')} question worth exactly {slot.marks} marks in total.
Technology: {'technology-free (Exam 1 conditions)' if slot.technology == 'free' else 'CAS calculator assumed (Exam 2 conditions)'}.
Difficulty band: {slot.difficulty}. Emphasis: {slot.emphasis or 'examiner choice'}.
Context: {slot.context_hint or 'examiner choice; a realistic setting with clear mathematical meaning, or pure mathematics'}.
Curriculum nodes to assess (TITAN, VCAA Study Design 2023–2027):
{want}
Mathematical structures already used elsewhere in this paper or request group (do NOT reuse the same combination of
objects, task chain and strategy):
{avoid}
Item id: {slot.id}."""


# ------------------------------------------------------------------------------------------- comparison
def _sym(text: str):
    return SM.evaluate(text) if text and text.strip() else None


def same_math(a, b) -> bool:
    """Exact comparison of two SymPy objects (numbers, expressions, sets, tuples, relations)."""
    if a is None or b is None:
        return False
    try:
        if isinstance(a, (list, tuple)) and len(a) == 1:
            a = a[0]
        if isinstance(b, (list, tuple)) and len(b) == 1:
            b = b[0]
        if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
            A, B = (sp.FiniteSet(*x) if isinstance(x, (list, tuple)) else x for x in (a, b))
            return same_math(A, B) if (A, B) != (a, b) else False
        if isinstance(a, sp.Set) or isinstance(b, sp.Set):
            return isinstance(a, sp.Set) and isinstance(b, sp.Set) and sp.simplify(sp.SymmetricDifference(a, b)) == sp.S.EmptySet \
                or a == b
        if isinstance(a, sp.Tuple) or isinstance(b, sp.Tuple):
            return isinstance(a, sp.Tuple) and isinstance(b, sp.Tuple) and len(a) == len(b) and all(map(same_math, a, b))
        if isinstance(a, sp.Equality) and isinstance(b, sp.Equality):
            return same_math(a.lhs - a.rhs, b.lhs - b.rhs) or same_math(a.lhs - a.rhs, b.rhs - b.lhs)
        if isinstance(a, sp.Equality):
            a = a.rhs
        if isinstance(b, sp.Equality):
            b = b.rhs
        if isinstance(a, sp.core.relational.Relational) or isinstance(b, sp.core.relational.Relational):
            return a == b or (hasattr(a, "as_set") and hasattr(b, "as_set") and a.as_set() == b.as_set())
        d = sp.simplify(sp.nsimplify(a) - sp.nsimplify(b)) if (getattr(a, "is_Float", False) or getattr(b, "is_Float", False)) \
            else sp.simplify(a - b)
        if d == 0:
            return True
        free = d.free_symbols
        if not free:
            va, vb = complex(sp.N(a, 30)), complex(sp.N(b, 30))
            return abs(va - vb) <= 1e-9 * max(1, abs(va))
        if len(free) == 1:
            s0 = next(iter(free))
            return all(abs(complex(sp.N(d.subs(s0, v), 30))) < 1e-9 for v in (0.31, 0.77, 1.9, 2.6))
    except (TypeError, ValueError, AttributeError, NotImplementedError):
        return False
    return False


def _endpoints(x):
    """An interval or a pair written as a tuple, list or two-element set -> its numbers in order (else None)."""
    if isinstance(x, sp.Interval):
        return [x.start, x.end]
    if isinstance(x, (sp.Tuple, list, tuple)):
        return list(x)
    if isinstance(x, sp.FiniteSet):
        return sorted(x, key=lambda v: float(sp.N(v)))
    return None


def close_decimal(a, b, places: int = 4) -> bool:
    """Equal at `places` decimals; an interval and the same pair of endpoints (a confidence interval written either
    way) compare endpoint by endpoint."""
    try:
        ea, eb = _endpoints(a), _endpoints(b)
        if ea is not None and eb is not None:
            return len(ea) == len(eb) and all(close_decimal(x, y, places) for x, y in zip(ea, eb, strict=True))
        return abs(float(sp.N(a)) - float(sp.N(b))) <= 0.5 * 10 ** (-places) + 1e-12
    except (TypeError, ValueError):
        return False


def places_of(*texts: str) -> int | None:
    """Fewest decimal places written in any of the texts (a rounded answer is compared at its own precision)."""
    import re

    found = [len(m) for t in texts for m in re.findall(r"\d\.(\d+)", t or "")]
    return min(found) if found else None


# --------------------------------------------------------------------------------------- verification
def verify(item: dict, slot: Slot) -> dict:
    """Author-side mathematical verification. Returns {'ok': bool, 'findings': [...], 'parts': {label: status}}."""
    from olympus_platform.grading.answers import parse_answer

    findings, parts = [], {}
    total = sum(p["marks"] for p in item["parts"])
    if total != slot.marks:
        findings.append(f"marks sum to {total}, slot requires {slot.marks}")
    if item["kind"] != slot.kind:
        findings.append(f"kind {item['kind']} but slot asks for {slot.kind}")
    for p in item["parts"]:
        if sum(r["marks"] for r in p["rubric"]) != p["marks"]:
            findings.append(f"({p['label']}) rubric marks {sum(r['marks'] for r in p['rubric'])} != part marks {p['marks']}")
    try:
        names = SM.define(item["definitions"])
    except Exception as e:  # noqa: BLE001 - any parse failure is a finding, never a crash
        return {"ok": False, "findings": findings + [f"definitions do not parse: {type(e).__name__}: {str(e)[:120]}"], "parts": {}}
    for a in item["assertions"]:
        try:
            v = SM.truth(a["claim"], names)
        except Exception as e:  # noqa: BLE001
            v = None
            findings.append(f"assertion unreadable: {a['claim'][:80]} ({type(e).__name__})")
            continue
        if v is False:
            findings.append(f"assertion FALSE: {a['claim'][:100]}")
        elif v is None:
            parts.setdefault("_assertions_undecided", []).append(a["claim"][:100])
    for p in item["parts"]:
        lab = p["label"]
        if p["answer_kind"] == "statement" or p["task_type"] in ("show_that", "explain_justify"):
            parts[lab] = "teacher_review"
            continue
        try:
            ans = SM.evaluate(p["answer_sympy"], names)
        except Exception as e:  # noqa: BLE001
            findings.append(f"({lab}) answer_sympy unreadable: {p['answer_sympy'][:60]} ({type(e).__name__})")
            parts[lab] = "failed"
            continue
        disp = parse_answer(p["answer_display"])
        if disp is None:
            findings.append(f"({lab}) the grader cannot read answer_display {p['answer_display']!r}")
        elif disp.kind == "expr" and getattr(ans, "is_number", False) and getattr(disp.value, "is_number", False):
            pl = places_of(p["answer_display"])
            if not (same_math(disp.value, ans) or (pl is not None and close_decimal(disp.value, ans, pl))):
                findings.append(f"({lab}) answer_display {p['answer_display']!r} is not the value of answer_sympy {str(ans)[:40]}")
        status = "unchecked"
        if p["check"].strip():
            try:
                chk = SM.evaluate(p["check"], names)
                pl = places_of(p["answer_sympy"])
                if same_math(chk, ans) or (pl is not None and close_decimal(chk, ans, pl)):
                    status = "cas_verified"
                else:
                    status = "failed"
                    findings.append(f"({lab}) CAS recomputation {str(chk)[:60]} differs from answer {str(ans)[:60]}")
            except Exception as e:  # noqa: BLE001
                findings.append(f"({lab}) check unreadable: {p['check'][:60]} ({type(e).__name__})")
        parts[lab] = status
    try:
        from olympus_platform.authoring.render import figure_svg, typesets

        err = typesets(item)
        if err:
            findings.append(f"the question text does not typeset in Typst: {err}")
        if (item.get("figure") or {}).get("show") and figure_svg(item) is None:
            findings.append("figure.show is true but a listed function cannot be drawn over the given ranges")
    except Exception as e:  # noqa: BLE001
        findings.append(f"typesetting check failed: {type(e).__name__}: {str(e)[:120]}")
    if item["kind"] == "multiple_choice":
        opts = item.get("options", [])
        if len(opts) != 5 or len(set(opts)) != 5:
            findings.append(f"multiple choice needs five distinct options, has {len(set(opts))}")
        if item.get("correct_option") not in list("ABCDE"):
            findings.append("correct_option must be one of A-E")
    return {"ok": not findings, "findings": findings, "parts": parts}


# ------------------------------------------------------------------------------------------ model steps
SOLVER_SYSTEM = """You are an independent solver for a VCE Mathematical Methods examination. Solve every part from
the question text only. Give each final answer exactly, in SymPy syntax (Interval(a, b), FiniteSet(...), Tuple(x, y),
Eq(y, ...), Rational(2, 3), sqrt(3), pi, exp(...), log(...)); use a decimal only when the question asks for one.
For multiple choice give the option letter in `choice` and its value as the answer of part "a".
If the question is ambiguous, unsolvable or has an error, say so in `problems_with_question`."""

REVIEW_SYSTEM = """You are the chief examiner reviewing an original VCE Mathematical Methods Units 3&4 question before it
may enter an examination. Judge strictly against the current VCAA Study Design and examination conditions.
Check: curriculum scope; technology condition; mathematical soundness of the question, answers, worked solutions and
rubric; realism and consistency of context, units and conditions; ambiguity; whether the student text leaks an answer;
for multiple choice whether exactly one option is correct; difficulty (1 = routine recall, 5 = hardest discriminating
VCE task); realistic minutes for a well-prepared student; teaching value. `accept` only if it could be printed as is.
Notation: mathematics is written in Typst math syntax inside $...$ (e.g. $frac(2, 3)$, $e^(-x/2)$, $log_e (x)$,
$integral_0^2 f(x) dif x$, $RR$); it is typeset correctly by the publishing system. Do NOT ask for LaTeX and do not
treat Typst notation as an error. Rubric wording that is clear to a VCE marker is acceptable; only request changes
that affect correctness, fairness, clarity to students, curriculum fit or marking reliability."""


def solve(gw, item: dict, school_id: str, route=None) -> dict:
    tech = "No calculator may be used." if item["design"]["technology"] == "free" else "A CAS calculator is available."
    r = run_task(gw, "independent_solve", school_id=school_id, prompt=f"{tech}\n\n{student_view(item)}", system=SOLVER_SYSTEM,
                 schema=SOLVE_SCHEMA, prompt_version="solve-v1", route=route)
    return {"data": r.data, "cost": r.cost_usd or 0.0, "model": r.model}


def compare_solution(item: dict, sol: dict, verification: dict) -> dict:
    names = SM.define(item["definitions"])
    got = {a["label"]: a for a in sol.get("answers", [])}
    out, agree, disagree = {}, [], []
    if item["kind"] == "multiple_choice":
        ok = (sol.get("choice") or "").strip().upper()[:1] == item["correct_option"]
        out["a"] = "agree" if ok else f"solver chose {sol.get('choice')!r}"
        (agree if ok else disagree).append("a")
        return {"parts": out, "agree": agree, "disagree": disagree}
    for p in item["parts"]:
        lab = p["label"]
        if verification["parts"].get(lab) == "teacher_review":
            out[lab] = "teacher_review"
            continue
        g = got.get(lab)
        if not g:
            out[lab] = "solver gave no answer"
            disagree.append(lab)
            continue
        try:
            mine = SM.evaluate(p["answer_sympy"], names)
            theirs = SM.evaluate(g["answer_sympy"], {})
            pl = places_of(p["answer_sympy"], g["answer_sympy"])
            ok = same_math(mine, theirs) or (pl is not None and close_decimal(mine, theirs, pl))
        except Exception as e:  # noqa: BLE001
            ok = False
            g = {**g, "note": f"unreadable: {type(e).__name__}"}
        out[lab] = "agree" if ok else f"solver: {g['answer_sympy'][:80]}"
        (agree if ok else disagree).append(lab)
    return {"parts": out, "agree": agree, "disagree": disagree}


def review(gw, item: dict, school_id: str, verification: dict, comparison: dict) -> dict:
    payload = {"student_view": student_view(item), "parts": [{k: p[k] for k in ("label", "marks", "answer_display", "worked_solution",
                                                                                  "rubric", "task_type")} for p in item["parts"]],
               "options": item.get("options"), "correct_option": item.get("correct_option"), "distractors": item.get("distractors"),
               "technology": item["design"]["technology"], "nodes": item["nodes"],
               "machine_checks": {"cas": verification["parts"], "independent_solver": comparison["parts"]}}
    r = run_task(gw, "quality_review", school_id=school_id, prompt=json.dumps(payload, ensure_ascii=False), system=REVIEW_SYSTEM,
                 schema=REVIEW_SCHEMA, prompt_version="review-v1")
    return {"data": r.data, "cost": r.cost_usd or 0.0, "model": r.model}


def review_findings(d: dict) -> list[str]:
    """The reasons a quality review does not accept an item (empty when it does)."""
    if d["verdict"] != "accept" or d["curriculum_fit"] == "out_of_scope" or d["technology_fit"] != "fits" \
            or not d["mathematically_sound"] or d["answer_leak_in_student_text"] or d["mc_single_correct"] == "no":
        return [f"review: {x}" for x in (d["required_changes"] or d["issues"] or [d["verdict"]])]
    return []


def recheck(gw, slot: Slot, old: dict, out_dir: Path, school_id: str = "olympus-dev") -> dict:
    """Judge a stored attempt again, unchanged, after a verifier fix: the same checks in the same order as produce().
    The stored solver answers are reused; only the quality review is a new model call. Appended, never replaced."""
    item = old["item"]
    ver = verify(item, slot)
    findings = list(ver["findings"])
    rec = {"slot": slot.__dict__, "engine": ENGINE, "prompt_version": old.get("prompt_version"), "recheck_of": old["id"],
           "id": f"{slot.id}-{uuid.uuid4().hex[:6]}", "item": item, "author_model": old.get("author_model"),
           "verification": ver, "cost": 0.0}
    if not old.get("solver"):
        findings.append("no stored independent solution to compare")
    elif ver["ok"]:
        comp = compare_solution(item, old["solver"]["answers"], ver)
        rec["solver"] = {**old["solver"], "comparison": comp}
        if old.get("solver_problems"):
            rec["solver_problems"] = old["solver_problems"]
        findings += [f"({lab}) independent solver disagrees ({comp['parts'][lab]})" for lab in comp["disagree"]]
    if not findings:
        try:
            rec["review"] = review(gw, item, school_id, ver, comp)
            rec["cost"] = round(rec["review"]["cost"], 5)
            findings += review_findings(rec["review"]["data"])
        except Exception as e:  # noqa: BLE001
            findings.append(f"review failed: {type(e).__name__}")
    pending = [lab for lab, s in ver["parts"].items() if s == "teacher_review"]
    rec.update({"status": "REJECTED", "findings": findings} if findings else
               {"status": "TEACHER_REVIEW_PARTS" if pending else "ACCEPTED", "teacher_review_parts": pending})
    _append(out_dir / "attempts.jsonl", rec)
    return rec


def author_once(gw, slot: Slot, nodes_text, school_id: str, feedback: list[str] | None = None, previous: dict | None = None):
    prompt = slot_prompt(slot, nodes_text)
    if feedback:
        prompt += ("\n\nYour previous version of this question failed these checks. Fix every one; keep what was good.\n"
                   + "\n".join(f"- {f}" for f in feedback) + "\n\nPrevious version:\n" + json.dumps(previous, ensure_ascii=False))
    r = run_task(gw, "item_authoring", school_id=school_id, prompt=prompt, system=AUTHOR_SYSTEM, schema=ITEM_SCHEMA,
                 prompt_version=PROMPT_VERSION)
    return r.data, (r.cost_usd or 0.0), r.model


def produce(gw, slot: Slot, nodes_text: dict, out_dir: Path, school_id: str = "olympus-dev", max_revisions: int = 2,
            review_on: bool = True, solve_route=None) -> dict:
    """Run the whole loop for one slot. Returns the final record (status ACCEPTED / TEACHER_REVIEW / REJECTED)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "attempts.jsonl"
    feedback, previous, cost = None, None, 0.0
    record = {}
    for attempt in range(max_revisions + 1):
        t0 = time.time()
        rec = {"slot": slot.__dict__, "attempt": attempt, "engine": ENGINE, "prompt_version": PROMPT_VERSION,
               "id": f"{slot.id}-{uuid.uuid4().hex[:6]}"}
        try:
            item, c, model = author_once(gw, slot, nodes_text, school_id, feedback, previous)
            cost += c
            rec.update(item=item, author_model=model)
        except (SchemaError, Exception) as e:  # noqa: BLE001 - a failed call is a recorded failed attempt
            rec.update(status="AUTHOR_FAILED", error=f"{type(e).__name__}: {str(e)[:200]}", cost=round(cost, 5))
            _append(log, rec)
            feedback = [f"the reply could not be used: {str(e)[:200]}"]
            continue
        ver = verify(item, slot)
        rec["verification"] = ver
        findings = list(ver["findings"])
        comp = {"parts": {}, "agree": [], "disagree": []}
        if ver["ok"]:
            try:
                sol = solve(gw, item, school_id, route=solve_route)
                cost += sol["cost"]
                comp = compare_solution(item, sol["data"], ver)
                rec["solver"] = {"model": sol["model"], "answers": sol["data"], "comparison": comp}
                if sol["data"].get("problems_with_question"):
                    rec["solver_problems"] = sol["data"]["problems_with_question"]
                for lab in comp["disagree"]:
                    findings.append(f"({lab}) an independent solver, given only the student text, did not reach the key "
                                    f"({comp['parts'][lab]}); either the key is wrong or the question does not determine it")
            except Exception as e:  # noqa: BLE001
                findings.append(f"independent solving failed: {type(e).__name__}")
        if not findings and review_on:
            try:
                rv = review(gw, item, school_id, ver, comp)
                cost += rv["cost"]
                rec["review"] = rv
                findings += review_findings(rv["data"])
            except Exception as e:  # noqa: BLE001
                findings.append(f"review failed: {type(e).__name__}")
        rec["seconds"] = round(time.time() - t0, 1)
        rec["cost"] = round(cost, 5)
        if not findings:
            pending = [lab for lab, s in ver["parts"].items() if s == "teacher_review"]
            rec["status"] = "TEACHER_REVIEW_PARTS" if pending else "ACCEPTED"
            rec["teacher_review_parts"] = pending
            _append(log, rec)
            return rec
        rec["status"] = "REVISE" if attempt < max_revisions else "REJECTED"
        rec["findings"] = findings
        _append(log, rec)
        record = rec
        feedback, previous = findings, item
    return record


def _append(path: Path, rec: dict):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
