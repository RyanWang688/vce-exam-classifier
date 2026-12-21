# ADR-0003 — Grading and error diagnosis (P3)

Status: accepted for development · Production: HOLD

## Decision

`olympus_platform/grading` grades each part of a stored submission against teacher-only answer
keys and writes `MarkingEvidence` and `ErrorDiagnosis` records. All of them are `PROVISIONAL`.
Students see marks only after a teacher confirms or overrides them (ADR-0002). Grading runs as
the system actor; teachers decide.

## Answer keys (teacher-only, never in the student view)

| key | source | trusted when |
|---|---|---|
| intermediate | every NEXUS task in `written.json` with a `verified_answer_expr` | NEXUS proof status `verified` |
| final (`stated_result`) | the last math in the last marking criterion | it equals a verified engine value, every listed value is one, or both finite interval endpoints are |
| MC | the ATHENA MC key; distractor notes per option | author key (not independently verified) |

**Finding on the live unified paper (seed 401).** The last verified NEXUS task is often *not* the
quantity the question asks for. In I1b it checks the integral equals 1, but the question asks for
k = 2/5. The original plan to use the last task as the final key would have marked correct
answers wrong, so the final key now comes from the rubric and is cross-checked against the
engine values.

With the cross-check, 57 of 100 written marks have a trusted final key. Most of the other 43 ask
for a parameter or a rule that NEXUS only checks indirectly. Three stated results differ from
every verified value on the same part: B2a (t=8 vs 11), B2c (t=8/2 vs π/2) and B3e (16/15 vs
8/3). These may be different quantities or authoring errors; the grader refuses them and they go
to the teacher.

## Marking policy

- **MC:** compare the choice with the key. A wrong choice is diagnosed from the designed
  distractor note (sign error, wrong operation, power rule, …).
- **Written, final answer:** compare symbolically (sympy: random rational sampling plus
  `simplify`). A numeric tolerance applies only when the student used decimals; it is half a unit
  in their last decimal place.
- **Full marks need a trusted key.** An untrusted key gives `abstained` with 0 marks, and the
  comparison is kept for the teacher.
- **Caps on full marks:**
  - A prompt that asks for two things is capped at marks − 1.
  - Parts that require working (show/justify/explain, or 3+ marks) get only the answer mark
    unless the working contains a verified intermediate.
- **Method marks for a wrong final answer:** one per distinct verified intermediate value found
  in the working, capped at marks − 1.
- **"Show that" parts:** the final line alone earns nothing.
- **"Exact" prompts:** a decimal answer earns no answer mark (`exact_answer_required`).
- **Abstain, never guess:** on unparsable text, integrals and limits in answers, named-function
  applications (`u(x)`, `f'(x)`), unknown functions, and multi-letter symbols.

## Diagnosis

The categories:
- `sign_error`
- `constant_factor_error`
- `chain_rule_or_factor_omitted`
- `arithmetic_or_rounding`
- `domain_restriction_ignored` (extra roots outside the stated domain, D2's learner-side twin)
- `missing_solutions`
- `solution_set_wrong`
- `endpoint_inclusion`
- `interval_wrong`
- `exact_answer_required`
- `invalid_step` (the first working line whose own `=` chain does not hold)
- distractor categories
- `unclassified`

Every diagnosis carries the part's curriculum nodes, a confidence level, and the IDs of the
evidence it rests on.

## Evidence

- `olympus_platform/tests/test_grading.py` has 9 tests on an original fixture. They cover MC and
  distractors, symbolic equivalence, factor diagnosis, method marks, domain diagnosis, exact
  answers, abstention on untrusted keys, invalid-step location, and the store pipeline (student
  blind until a teacher confirms; only the system actor grades).
- **Simulation on the live paper:**
  - The rubric's stated result, used as the student answer, earns full credit on every trusted
    key: 57 marks, plus 20/20 MC.
  - Negated answers earn 0 and are diagnosed `sign_error`.
  - Every wrong MC choice earns 0.

## Not done (later phases)

- Handwriting and OCR input. The `WorkingStep.kind` field exists; no OCR engine is installed and
  none is downloaded.
- Rubric-criterion-level marking of free-text reasoning. Teacher only for now.
- Trusted keys for parameter and rule answers. This needs NEXUS to export the asked quantity per
  part, which should go into the ATHENA–NEXUS exchange contract.
