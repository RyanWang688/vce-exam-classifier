# ADR-0009 — End-to-end acceptance with three virtual students (P9)

Status: accepted for development · **Production: HOLD (unchanged)**

## What was run

`python -B -m olympus_platform.acceptance.virtual_students D:/workshop/vce-olympus-runs/p9-acceptance-20261221-155318 --seed 402`

- **Driven through the API only.** Every step goes through API v1 (`TestClient`, so no port is opened). Generation
  is real: `POST /v1/assessments/generate` runs the OLYMPUS pipeline under `OLYMPUS_PROFILE=unified`.
  - Seed 402 is the 120-mark exam (MM-1 40 + MM-2 80).
  - Seed 403 is a second paper that is reviewed and never assigned. It is the practice bank for the
    adaptive quizzes.
  - Wall time: 209.5 s.
- **Three labelled virtual students** (`labels.kind = virtual`). Their answers are generated from
  teacher-side keys by a declared profile:
  - **S1 strong:** correct answers with verified working.
  - **S2 sign:** negates calculus results and picks sign distractors.
  - **S3 domain:** adds an out-of-domain root and gives decimals where exact values are asked for.
- **Simulated parts, said plainly:**
  - **Student answers:** this tests the *platform*, not mathematical solving.
  - **Teacher review and confirmations:** a script accepts every provisional mark and diagnosis.

## Result: 27/27 checks

| # | check | observed |
|---|---|---|
| 1–2 | generation job → REQUIRES_HUMAN_REVIEW; 2 DRAFT/HOLD papers totalling 120 marks | MM-1-402 (40), MM-2-402 (80) |
| 3 | student cannot open a DRAFT | 403 |
| 4 | publish blocked until every unverified part is acknowledged | 22 + 42 parts acknowledged |
| 5 | student view has no rubric, keys, solutions, verification, curriculum or skills | none present |
| 6 | sit all 120 marks; scores separate the profiles | awarded S1 74, S2 26, S3 67; **43 marks abstained for every student** |
| 7–9 | diagnoses match the profiles | S2 sign_error; S3 domain_restriction_ignored, exact_answer_required, arithmetic_or_rounding; S1 none |
| — | students see feedback only after the teacher confirms | 9/9 sittings |
| 10 | mastery explainable and ordered | mean estimate S1 0.761 > S3 0.722 > S2 0.402; student cannot read raw mastery |
| 11 | adaptive quizzes: one shared common block, personal blocks differ | S1 9, S2 12, S3 10 marks; S2 also produced 3 generation requests (bank too thin for its weak nodes) |
| 11b | a student cannot open another student's quiz | 403 |
| 12 | weekly reports hidden until approved and released; common/personal split; pseudonymous | 3/3 |
| 12b | interventions | S2: 3 nodes, 6 actions. S1 and S3: none |
| 13 | privacy and cost | cross-student 403, external-training consent off, audit chain verified (1352 events), **0 external model calls** |

## Honest limits found by this run

1. **43 of 120 marks abstain for every student.** Only 57/100 written marks have a final key that is
   both trusted and cross-checked (ADR-0003). The grader returns "needs teacher" for the other
   43 marks; it does not guess. Raising this coverage is the most valuable next step for the grading
   engine.
2. **CORRECTED by measurement (see ADR-0012): the seed varies numbers, not structure.** Across seeds 401/402/5549/9654,
   only 4–11 of 45 written parts have identical text, but 21–30 of 45 have identical structure once numbers are masked.
   The original claim follows. **Seed varies only the multiple-choice section.** In the written section, seeds 401 and 402 give
   identical keys; only MC content changes, because the written items are selected by domain and
   variant. As a result, S1/S2/S3 totals match between the seed-401 dry run and this live run.
   A new seed is therefore not new written-item evidence. Coverage studies must vary
   `domain`/`variant`.
3. **S3 got no intervention.** Its errors are spread over many nodes, and none falls below the
   intervention threshold, even though its report lists 12 misconception instances. The intervention
   rule may need a misconception-count trigger as well as the mastery trigger. Not changed here.
4. **Independent solving (D4, 2/120) is untouched.** The virtual students answer from keys, so this
   run says nothing about the platform solving unseen questions.
5. **Everything stays under Production HOLD.** Assignment is restricted to virtual students, and no
   real learner data was used.
