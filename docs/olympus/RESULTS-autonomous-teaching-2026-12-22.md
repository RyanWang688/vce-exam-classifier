# OLYMPUS autonomous teaching — results of the 2026-12-22 round

Production status: **HOLD**. All students are simulated (synthetic). Handwriting is font-rendered and marked
SIMULATED SAMPLE. Reference marks come from a model, not a human. Teacher certification is pending, so every
product is frozen. The frozen protocol is `olympus_platform/authoring/protocol/protocol-*.json`; the budget and
harness deviations are in `protocol/DEVIATION-2026-12-22-budget.md`. Run data is under `D:/workshop/vce-olympus-runs/autonomous/`.

## Examinations
| exam | state | detail |
|---|---|---|
| Exam 1 (40 marks, tech-free) | complete, pressed, review package built | 8/8 slots; E1-Q8 has teacher-review parts. `exam1/press/*.pdf`, `exam1/review-package/` |
| Exam 2 at the end of the round (20 MC + 60 written, CAS) | **FROZEN_INCOMPLETE**; completed later the same day, see the addendum | 21 accepted, 2 teacher-review-parts (A9, B4), **B3 rejected after 9 attempts**, **B5 not attempted** (cap). `exam2/FROZEN-INCOMPLETE.json` |

B3's failures are partly verifier defects that were fixed after the run. `erfc` was missing from the safe
namespace, and a confidence interval written as a tuple did not match the same Interval. Both now have tests.
B3 and B5 have to be authored again before Exam 2 can be pressed or certified. Removing a slot is not allowed.

## Diversity (frozen rule: at most 1 duplicate pair per group AND mean task Jaccard distance >= 0.5)
| group | items | status | dup pairs | mean Jaccard | verdict |
|---|---|---|---|---|---|
| G1 optimisation | 4 | 3 accepted, 1 teacher-review | 0 | 0.683 | PASS |
| G2 domain/inverse | 4 | 4 accepted | 0 | 0.444 | **FAIL** |
| G3 continuous pdf | 4 | 4 accepted | 0 | 0.000 | **FAIL**: all four items have the same task chain |
| G4 circular model | 4 | 2 accepted, 2 rejected | 0 | 0.675 (all) / 0.75 (accepted) | PASS |
| G5 binomial / proportions | **3 of 4** | 3 accepted | 0 | 0.850 | PASS on n=3 (cap reached; short of the protocol count) |

No two authored items share a signature: 0 duplicate pairs across the 19 items. The task chain, however, is
still repeated inside a narrow emphasis (G3). The template control in the frozen rule was **not run**, because the
signature needs the paid tagger. The baseline comparison therefore rests on the historical
"288/288 written slots repeated a structure", which is not measured the same way.

## Teaching loop (3 virtual students A/B/C, 7 cycles: diagnostic, 5 weekly, 2 monthly)
| criterion | value | n | rule | verdict |
|---|---|---|---|---|
| OCR final-answer accuracy | 0.908 | 141 | >= 0.90 | PASS (cycles 0-4: 0.876; cycles 5-6: 1.0 after the harness fix) |
| part linking | 1.0 | 141 | >= 0.95 | PASS |
| marking agreement with reference | 0.95 | 120 | >= 0.80 | PASS |
| false award | 0.0 | 120 | <= 0.05 | PASS (false deduction 0.034 reported) |
| diagnosis recall | 0.547 | 64 | >= 0.60 | **FAIL** |
| personal targeting | 1.0 | 21 | >= 0.50 | PASS |
| transfer to a new structure | 1.0 | 24 | = 1.0 | PASS |
| isolation | pass | 48 | all | PASS |
| teacher loop | — | 0 | all | **NOT MEASURED**: the teacher is simulated by the reference, which is not an independent test |

Diagnosis recall fails mainly on intended errors that leave no written trace the diagnoser can quote (domain
ignored, incomplete, formula misuse). It also fails on MC items, where the diagnoser names "distractor selected"
instead of the underlying error.

Knowledge states after 7 cycles: most nodes are still `insufficient_evidence`, because papers are short and
synthetic. `learning`, `needs_reinforcement` and one `regressed` appear. No node reached `mastered`.

## Kept failure runs
`pilot-1`, `diversity-run1-verifier-defects`, `exam1-run1-verifier-defects`, `teaching-run1-harness-defects`,
`teaching-run2-diagnosis-truncation`, `teaching-run3-snapshot-before-review`.

## Paid API cost, this round (USD, from the ledgers)
| run | cost |
|---|---|
| pilot-1 | 0.110 |
| diversity-run1 (verifier defects) | 0.692 |
| exam1-run1 (verifier defects) | 0.365 |
| exam1 | 1.037 |
| diversity G1-G5 | 3.222 |
| exam2 (incomplete) | 3.731 |
| teaching run1 / run2 / run3 (7 cycles) | 0.081 / 0.176 / 1.700 |
| **total** | **11.11** (frozen round cap was 8.00; deviation recorded) |
| exam2 completion (addendum) | 0.366 |
| **total with the addendum** | **11.48** |

## Addendum, 2026-12-22: Exam 2 completed

The owner approved up to USD 1.50 more. USD 0.366 was spent (exam2 ledger 3.731 -> 4.097). Exam 2 now has 25/25 slots
and 80 marks: 21 accepted, 4 with teacher-review parts (A9, B3, B4, B5). It is pressed, with a review package in
`exam2/review-package`. It stays frozen until a teacher certifies it. Production: HOLD.

- **B3** was filled from a stored attempt, not authored again. Under the fixed verifier, attempts 3, 5 and 9 of 9 pass
  the CAS check and agree with their stored independent solutions. They went to quality review in that order, set
  before the run. Attempt 3 was refused (wrong intermediate value in a worked solution); attempt 5 was accepted.
  Attempt 9 was not reviewed.
- **B5** was accepted on its second attempt.
- **Another verifier defect:** `erfinv` was missing, so an inverse-normal key was read as an unknown symbol.

Defects found by reading the pressed pages; the automatic checks had passed all of them:

- **Figures had axes but no curves.** The author listed rules (`x**3-3*x+2`), the renderer looked up names, and it
  skipped what it did not find. It now draws both, and refuses the item if any listed function cannot be drawn.
- **The B5 caption gave away the answer to part (c)** ("for a = 2"). The figure was removed. The solver and reviewer
  had never been shown figures or captions, so their results apply to the text as printed. Both now see the caption
  and the listed functions.
- **A9, B1, B2 and B4 keep figures that no solver or reviewer saw.** They were checked by eye only and are flagged for
  the teacher. Accepted diversity items also carry figures from the old path; none of them has been pressed or
  checked again.
- `f_a(x)` was typeset with `(x)` in the subscript (A7), and multiple-choice questions split across pages. Both fixed.

Open points:

- B3 uses X for two different variables, in parts (a) and (b). The reviewer refused this in an earlier version and
  accepted it here. Flagged for the teacher.
- The solver comparison uses the fewest decimal places written on either side, so a coarsely rounded solver answer
  (0.9 for 0.8651) counts as agreement. Not changed here.
- In `exam2/FROZEN-INCOMPLETE.json` (kept as written) the per-slot costs of slots with several attempts add up running
  totals: B3 shows 1.618 but cost 0.777; B4 shows 0.958 but cost 0.541. The ledger totals are right.

The diversity and teaching-loop verdicts above are unchanged.
