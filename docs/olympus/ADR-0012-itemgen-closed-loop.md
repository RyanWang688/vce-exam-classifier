# ADR-0012 — Structure-diverse original items and the closed teaching loop (local only)

Status: accepted for development · Production: HOLD · No external model calls

## 1. The seed problem, measured

Written parts of OLYMPUS papers were compared across seeds 401, 402, 5549 and 9654.

| comparison against seed 401 | identical text | identical after masking numbers |
|---|---|---|
| seed 402 | 11/45 | 30/45 |
| seed 5549 | 4/45 | 27/45 |
| seed 9654 | 5/45 | 21/45 |

The seed reparameterises. It does not change the reasoning task, the context or the function family.

## 2. `olympus_platform/itemgen` (olympus-itemgen/1)

### Structures

Six distinct reasoning structures, each with several function families and real-world contexts:

| structure | families / variants |
|---|---|
| density construction + tail probability | linear, quadratic, trig |
| constant from an integral condition | polynomial, exponential, trig, chain-rule recognition |
| accumulating conditions | all values first, then the unique value |
| coefficients from a derivative identity | polynomial, exponential, trig |
| periodic model | range, time of maximum, fastest rise |
| inverse function and its domain | exponential |

### Gates for every item

1. **Independent round trip.** `adjudicate_questions` must verify every final key. The solver sees only
   the student view.
2. **Originality.** The item's signature and number-masked text must be new against every DRAFT,
   REVIEWED or PUBLISHED assessment of the school.
3. **Curriculum fit.** The intended node is recorded together with TITAN's independent mapping, and
   disagreements are flagged for the teacher.
4. **Difficulty.** A heuristic estimate, labelled *uncalibrated*.

Every rejected draft is kept with its reason.

### Service and API

`POST /v1/items/generate {nodes|misconceptions, count, seed}` returns a **DRAFT** practice set. The
teacher reviews and publishes it before any use. When no verified structure covers a target, the
response says so; nothing is invented.

### Coverage limit

Only nodes and misconceptions that map to these six structures can be served. Everything else is
reported as `unsupported_nodes`. Wider coverage is the job of AI-API generation, which needs paid
calls that are not yet authorised.

## 3. Defects found and fixed while building the loop

| defect | effect | fix |
|---|---|---|
| `equivalent()` judged `x>3` different from itself | every unbounded-interval answer was marked wrong | infinite endpoints compare exactly |
| bare `[a, b]` was not read as an interval | ranges written that way could not be graded | `[a, b]`, `[a, b)`, `(a, b]` accepted; bare `(a, b)` stays ambiguous |
| inverse-function solve failed when the constant was positive | `inverse not unique` | branch chosen by a numerical check inside the range |
| a regenerated report on the same day returned 409 | teachers could not refresh a report after new evidence | reports are versioned (`…:v2`) |
| a recurring error never faded | advice ignored later success | saturation at 4 plus the error rate in the last 6 valid attempts on the affected nodes |
| marks the grader leaves to the teacher counted as failures before review | mastery dropped and a strong student got a false intervention | `pending_teacher_marks` is unassessed while PROVISIONAL; state `correct_pending_teacher` |
| acceptance harness reduced `A=1, B=2` and `k=0 or k=1` to their last value | test-only: the virtual students under-answered | assignment lists are kept whole |

## 4. Closed-loop acceptance (local, 38/38)

Paper: seed 402. Bank: seed 5549. Generated practice: seeds 1000+ and 2000+.

### Trajectories

- **S1:** strong throughout.
- **S2:** improves after remediation.
- **S3:** keeps making domain and exactness errors.

### Steps

1. The first exam produces error-pattern interventions:
   - S2: `sign_error`;
   - S3: `domain_restriction_ignored` (spread across nodes);
   - S1: none.

   S1 does get one node-level flag, on inverse functions, because its response gave only the domain
   where the rule was also asked for. The flag is correct for what S1 submitted.
2. For S2 and S3, a remediation set and a retest set are generated from the intervention's
   misconceptions, reviewed and published by the (simulated) teacher, sat, and graded.
3. **The advice changes with the new evidence.**
   - S2: `sign_error` goes from proposed to not proposed; the trend is reported as historical.
   - S3: `domain_restriction_ignored` stays proposed.
4. **Mastery on the targeted nodes:**
   - S2: 0.276 → 0.455.
   - S3: unchanged at 0.668.
5. **The same node is assessed through different structures.** For S2 on AOS3.C02, the identity items
   cover polynomial, trig and exponential families, all correct after remediation. For S3 on AOS4.C09,
   the density items cover linear and trig families, each 3/4.
6. Weekly, monthly and annual reports are drafted for all students. They still need teacher approval.

### Simulated, stated plainly

- **Student answers:** produced from teacher-side keys by a declared profile and trajectory.
- **Teacher review:** a script accepts every provisional record.
