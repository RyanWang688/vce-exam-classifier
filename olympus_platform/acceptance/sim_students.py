"""Simulated learners with distinct, declared learning profiles (acceptance only; never real students).

A model writes each simulated student's working for the student-visible questions only (no keys, no
solutions), following that student's profile. Every intended error is declared per part so diagnosis can be
scored against it. The work is labelled synthetic wherever it is stored.
"""

from __future__ import annotations

PROFILES = {
    "A": {"label": "Student A (simulated)",
          "profile": "Solid basic skills: routine differentiation, integration, evaluation and standard probability are "
                     "almost always correct. Struggles with complex modelling: in multi-step context or optimisation parts, "
                     "often sets up the wrong model or equation (wrong constraint, wrong quantity optimised) or stops part "
                     "way. Rarely makes algebra slips."},
    "B": {"label": "Student B (simulated)",
          "profile": "Understands concepts and chooses correct methods, but frequently makes algebraic and sign errors: "
                     "drops a negative sign, mis-expands brackets, mishandles fractions or index laws, chain-rule factor "
                     "slips. Errors then carry through to later lines."},
    "C": {"label": "Student C (simulated)",
          "profile": "Strong, fast calculator; computations are usually right. Tends to ignore stated domains and "
                     "conditions (gives solutions outside the domain, forgets endpoints or restrictions), gives decimal "
                     "approximations where exact values are required, and omits units or required rounding."},
}

ERROR_TYPES = ["none", "concept", "formula_misuse", "modelling", "domain_ignored", "sign_error", "algebra_error",
               "arithmetic_error", "logic_error", "graph_misread", "probability_condition", "incomplete",
               "units_precision", "exact_value_required"]

_S = {"type": "string"}
WORK_SCHEMA = {
    "type": "object",
    "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
        "question": _S, "part": _S,
        "lines": {"type": "array", "items": {"type": "object", "properties": {"text": _S, "crossed_out": {"type": "boolean"}},
                                             "required": ["text", "crossed_out"], "additionalProperties": False}},
        "final": _S, "blank": {"type": "boolean"},
        "intended_errors": {"type": "array", "items": {"type": "string", "enum": ERROR_TYPES}},
        "error_note": _S},
        "required": ["question", "part", "lines", "final", "blank", "intended_errors", "error_note"], "additionalProperties": False}}},
    "required": ["parts"],
    "additionalProperties": False,
}

SYSTEM = """You play ONE simulated Year 12 VCE Mathematical Methods student sitting an examination on paper, for testing
a marking system. Write the working exactly as that student would write it on paper, line by line, in plain linear
maths: fractions (a)/(b), powers x^2 or e^(2x), sqrt(x), log_e(x), intervals [a, b). Follow the student's profile
faithfully: make the kinds of mistakes the profile describes, where such a student realistically would (not in
every part), and otherwise solve correctly. Occasionally (at most twice per paper) cross out a wrong start
(crossed_out true) and continue. A student may leave a hard part blank (blank true, no lines). `final` is the
student's final answer line exactly as written (it must also appear as the last non-crossed line).
Labels: "question" is the question number only ("3"), "part" is the part letter only ("b"); for a multiple-choice
question use part "a" and write only the chosen letter as final. Give one entry for every part of every question,
in order. Keep working concise: the lines a student would actually write, not commentary.
For every part declare intended_errors ("none" if the student answers correctly) and a short error_note."""


def work_prompt(profile_key: str, questions_text: str, technology: str) -> str:
    p = PROFILES[profile_key]
    tech = "No calculator allowed." if technology == "free" else "CAS calculator available (write what you would write)."
    return f"Student profile: {p['profile']}\n{tech}\n\nExamination questions:\n{questions_text}"


def questions_text(questions) -> str:
    out = []
    for q in questions:
        out.append(f"Question {q.number}. {q.context_text}")
        if q.kind == "multiple_choice":
            out += [f"  {chr(65 + i)}. {o}" for i, o in enumerate(q.options)]
        else:
            out += [f"  {p.id.rsplit(':', 1)[-1]}. {p.text} [{p.marks} marks]" for p in q.parts]
    return "\n".join(out)


def simulate(gw, profile_key: str, questions, technology: str, school_id="olympus-dev") -> tuple[dict, float]:
    from olympus_platform.gateway.tasks import run_task

    r = run_task(gw, "student_simulation", school_id=school_id, prompt=work_prompt(profile_key, questions_text(questions), technology),
                 system=SYSTEM, schema=WORK_SCHEMA, prompt_version="simstudent-v2")
    return r.data, (r.cost_usd or 0.0)
