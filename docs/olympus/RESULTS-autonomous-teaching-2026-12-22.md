# OLYMPUS autonomous teaching — results of the 2026-12-22 round

Production status: **HOLD**. All students are simulated (synthetic). Handwriting is font-rendered and marked
SIMULATED SAMPLE. Reference marks come from a model, not a human. Teacher certification is pending, so every
product is frozen. The frozen protocol is `olympus_platform/authoring/protocol/protocol-*.json`; the budget and
harness deviations are in `protocol/DEVIATION-2026-12-22-budget.md`. Run data is under `D:/workshop/vce-olympus-runs/autonomous/`.

## Examinations
| exam | state | detail |
|---|---|---|
| Exam 1 (40 marks, tech-free) | complete, pressed, review package built | 8/8 slots; E1-Q8 has teacher-review parts. `exam1/press/*.pdf`, `exam1/review-package/` |
| Exam 2 (20 MC + 60 written, CAS) | **FROZEN_INCOMPLETE** | 21 accepted, 2 teacher-review-parts (A9, B4), **B3 rejected after 9 attempts**, **B5 not attempted** (cap). `exam2/FROZEN-INCOMPLETE.json` |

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
