# ADR-0010 — Response states and multi-signal intervention triggers

Status: accepted for development · Production: HOLD

## Response states (`olympus_platform/learner/states.py`)

Every mark of every assigned assessment is in exactly one state:

| state | meaning | moves mastery? |
|---|---|---|
| correct | all marks earned | yes |
| partial | some marks earned | yes |
| incorrect | no marks earned on an attempted, gradable part | yes |
| not_attempted | no response, a blank response, or an explicit non-answer ("not sure", "?", "-") | no |
| not_yet_graded | submitted, no marking evidence yet | no |
| cannot_auto_grade | the grader abstained (no trusted key, unreadable answer) | no |

`teacher_reviewed` is a separate flag. A teacher *confirming* an abstention or a non-attempt does not
turn it into evidence; only a teacher *override* (a mark the teacher entered) does.

**Defect fixed.** Before this change, a blank multiple-choice or written answer was recorded as
`abstained`. Unanswered parts were therefore counted as "cannot auto-grade", and parts with no
response got no record at all. Grading now writes a record for every part of the assessment.

**API.** `GET /v1/submissions/{id}/status` returns the per-part state and the marks in each state.
The grading result also carries `marks_by_state`.

## Interventions (`olympus_platform/reports/triggers.py`, olympus-triggers/1)

A single mastery threshold is replaced by five scored, explained signals. A target is proposed when its
priority is at least 1.0. Signals:

| signal | fires when |
|---|---|
| weak_node | the node is weak; the score is scaled by evidence confidence |
| recurring_error | the same error category appears on 2 or more parts; weighted by confidence × review status × recency, then by severity |
| severe_error | a high-severity category, either teacher-confirmed or diagnosed with high confidence |
| declining | the estimate dropped by 0.15 or more since the previous estimate |
| thin_evidence | negative signals on a node with insufficient evidence; the action is "ask a diagnostic item", not drilling |

Rejected diagnoses carry no weight.

**API.** `GET /v1/students/{id}/intervention-signals` returns every signal with its reasons.

## Effect on the P9 acceptance (seed 402 paper, seed 5549 bank; 28/28)

- **S3 (spread domain/exactness errors) now gets a plan:** `recurring_error`, covering 6 nodes and
  6 actions. Under the old threshold rule it got none.
- **S2 still gets a plan; S1 still gets none.**
- **Marks by state, out of 120:**
  - S1: 70 correct, 7 partial, 2 not attempted, 41 cannot auto-grade.
  - S2: 25 correct, 2 partial, 50 incorrect, 2 not attempted, 41 cannot auto-grade.
  - S3: 59 correct, 15 partial, 3 incorrect, 2 not attempted, 41 cannot auto-grade.
- **Correction to ADR-0009:** the earlier "43 abstained" included 2 marks that were really not
  attempted. The true figure is 41 marks the machine cannot grade.
