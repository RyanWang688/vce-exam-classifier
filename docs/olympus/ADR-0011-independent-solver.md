# ADR-0011 — Independent tool-augmented solver and key adjudication

Status: accepted for development · Production: HOLD · No external model calls (local SymPy, Z3, Math-Verify only)

## Problem

On the seed-402 paper, 41 of 120 marks could not be auto-graded. In 40 of them the cause was the key, not
the grader: the rubric's stated result had never been checked independently (ADR-0003). The remaining
mark had a key that is not machine-readable.

## Decision

### 1. Independent solver (`olympus_platform/solver/`)

`solve_question` accepts only the student view of a question. It raises `PermissionError` if any
teacher-only field is present: keys, rubric, solutions, verification, MC key or distractors. A test also
scans the solver source for any reference to those fields.

From the printed text, the solver rebuilds:
- function definitions, which may refer to each other;
- domains;
- densities, whether declared in the stem or inline;
- given equations;
- identities stated "for all x".

Conditions carry across the parts of a question. A part that says "Instead" or "Replace" starts again
from the stem's conditions only.

Task types recognised so far:
- unknown constants, with the complete real solution set;
- coefficients from an identity;
- density normalisation, with a Z3 proof that a polynomial density is non-negative;
- the tail probability Pr(X > t);
- the time of a maximum, the time of the fastest rise, and the range on the stated domain;
- an inverse function and its domain;
- a derivative in terms of a generic inner function.

Anything else, more than one solution where one value is asked for, or a failed self-check gives an
abstention with a reason.

### 2. Adjudication (teacher side, `solver/adjudicate.py`)

The adjudicator compares the independent result with the stated key using our symbolic equivalence.
Math-Verify runs as a second opinion, in plain-expression mode with its process timeouts turned off,
because they fail on Windows.

| outcome | effect |
|---|---|
| agreement | the key becomes trusted, with engine `olympus-solver/1+olympus-adjudicate/1` recorded |
| Math-Verify positively disagrees | the key is not trusted |
| conflict | listed in `Assessment.source.independent_solver`; never auto-resolved |

## Results on the seed-402 paper

| measure | before | after |
|---|---|---|
| marks with a trusted key (MC key or verified final key) | 77 | **93** |
| cannot auto-grade, strong virtual student | 41 | **25** |
| strong student's awarded marks | 74 | 87 |

- **Newly trusted keys:** I1b, I7b (needs I7a's condition), I8b, I8c, B2a, B2c, B3a, B3b. Total 16 marks.
- **Conflicts:**
  - I1a: our check agrees, but Math-Verify cannot read the prime notation. The key stays untrusted.
  - I4a: the solver answered the range, while the key states the asymptote. The comparison is
    incomplete; the key is already trusted, and the conflict is listed for the teacher.
- **Acceptance:** 28/28.

## Still open, and honestly so

- **25 marks are still not auto-gradable.** Causes:
  - B1a and B5a need the printed figure. The solver does not read graphs yet.
  - B3e, B4d, B4e, B5b, B5c and B5e need richer modelling: piecewise functions, a parameter in the
    dial rule, an argument rather than a value.
  - I4b: the inverse/domain path still abstains.
  - I5c asks for an argument and has no key.
- **Independent-solving coverage:** the solver solved 11 of the 45 written parts (21 marks). Several
  trusted parts, such as probability, sets from graphs and displacement, are not recognised yet. This is
  the measure to grow, and it is reported as is rather than against a reduced denominator.
- **Several stated keys look odd.** "24-12p" for "the smallest load p", and "t=T" for a greatest
  magnitude. They stay untrusted until the solver covers those tasks and a teacher looks at them.
