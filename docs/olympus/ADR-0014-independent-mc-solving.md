# ADR-0014 — Independent solving of multiple-choice items

Status: accepted (2026-12-21). Production status: HOLD.

## Context

Up to ADR-0013 the adjudicator checked only written parts. Multiple-choice items were auto-graded against
`Question.mc_key`, the author's letter, which nothing had checked independently. Earlier reports counted
those 20 marks per paper as "trusted". That was wrong. The honest figure on the regenerated seed-402 paper
was 93/120 independently confirmed, not 113/120.

## Decision

1. `olympus_platform/solver/mc.py` solves an MC item from the **student view only**. It refuses any
   FORBIDDEN field, and the solver source does not mention the key, distractors or rubric. It first
   computes the stem's value **without looking at the options**. It answers only when exactly one option
   equals that value symbolically. No match, or two matching options (a defective item), means it
   abstains; it never guesses. It covers 18 stem families: area, mean value, chord, rate, normal,
   translation, discriminant, quadratic extremum, preimage, period, linear-transform variance,
   standardisation, draws without replacement, pooled proportion, binomial, density mean, log equation,
   and evaluation of composed functions, derivatives and integrals.
2. Adjudication sets the teacher-only field `Question.mc_key_status`. The field is hidden from students
   and is FORBIDDEN to the solver.
   - `confirmed` requires both conditions:
     - the independent choice equals `mc_key`;
     - the keyed option equals the author's value key.

     The value key is then marked verified by `olympus-solver/1+olympus-adjudicate/1`.
   - `disputed`: the letter disagrees, or the value key disagrees. The item goes to teacher review, with
     the solver's option as a suggestion that is never applied.
   - `unchecked`: the solver abstained.
   - `None`: a teacher-authored item, graded as before.
3. The grader **abstains** on `disputed` and `unchecked` MC items with "key not trusted", so they become
   `cannot_auto_grade`. A wrong key never scores a student.

## Results

| paper | MC confirmed | independently confirmed marks | not confirmed |
|---|---|---|---|
| seed 402, regenerated templates | 20/20 | **118/120** | I5c, an argument with no key |
| seed 402, old templates | 20/20 | 113/120 | I5c; B1a key incomplete; B4e conflict (old template defects, fixed in fa9ed72) |
| seed 401 | 20/20 | 113/120 | same three |
| bank 5549 | 20/20 | 113/120 | same three |

Adversarial check on the three real papers: for every MC item, the key letter was swapped to each other
option, and separately the value key was corrupted. That makes 300 mutations, and none of them was
confirmed.

Fast acceptance on the regenerated paper: 38/38. External calls: 0.

## Consequences

- MC marks now count as trusted only after independent confirmation, and every report states the
  independent figure.
- A stem family the solver does not know yields `unchecked`. The item is then teacher-graded, never
  auto-graded. To widen coverage, add a family to `mc.py` together with a test in `tests/test_mc.py`.
