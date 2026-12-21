# ADR-0008 — API v1 (P8)

Status: accepted for development · Production: HOLD · Local only (127.0.0.1)

## Decision

The API is built on FastAPI, which was already in the unified runtime lock (`olympus_platform/api/app.py`).
- **Auth:** bearer tokens issued by the store; only their SHA-256 hash is kept. Every route
  resolves the token to an `Actor`, and the store enforces every access rule (ADR-0002).
- **Errors:** 401 for a missing or invalid token, 403 for a forbidden action or policy refusal,
  409 for a rejected state change, 404 for a missing record.
- **Hosting:** `run_api.py` binds to 127.0.0.1 only. The port is never exposed and no token is
  shared.

## Endpoints

| method | path | who | what |
|---|---|---|---|
| POST | /v1/assessments/generate | teacher | queues a job. The worker runs the real OLYMPUS pipeline under `OLYMPUS_PROFILE=unified` in a subprocess and imports the sealed bundle as DRAFT assessments. The job ends at REQUIRES_HUMAN_REVIEW. |
| GET | /v1/jobs/{id} | staff | job status and result |
| POST | /v1/assessments/adaptive | teacher | per-student DRAFT quizzes, common + personal blocks (ADR-0005) |
| POST | /v1/assessments/diagnostic | teacher | DRAFT diagnostic quiz |
| GET | /v1/assessments/{id} | all | role-filtered view: no rubric, keys, solutions, verification or source for students |
| POST | /v1/assessments/{id}/review | teacher | DRAFT → REVIEWED |
| POST | /v1/assessments/{id}/publish | teacher | needs review, acknowledgement of each unverified part, and a reason; production stays HOLD |
| POST | /v1/assessments/{id}/assign | teacher | while on HOLD, virtual students only |
| POST | /v1/assessments/schedule, /v1/schedule/run | teacher | plan recurring quizzes; draft the due ones |
| POST | /v1/submissions | student | immutable submission; `supersedes` for resubmission |
| POST | /v1/submissions/{id}/grade | teacher | grading runs as system; results are PROVISIONAL; mastery recomputed |
| POST | /v1/submissions/{id}/feedback | teacher | confirm or override marks and diagnoses; returns feedback drafted by the local gateway (no external model) |
| GET | /v1/submissions/{id}/feedback | teacher, student | students see only teacher-confirmed items |
| GET | /v1/students/{id}/mastery | staff | explainable node estimates (students: 403; they see mastery via released reports) |
| GET | /v1/students/{id}/learning-history | all (scoped) | submissions, marks and assignments |
| GET, POST | /v1/students/{id}/reports, POST /v1/reports/{id}/decision | teacher (POST), scoped GET | draft, approve and release |
| POST | /v1/students/{id}/interventions, /v1/interventions/{id}/decision | teacher | propose and approve |

## Tests and fixes

- `olympus_platform/tests/test_api.py` runs the whole flow over HTTP: generation with a stub
  generator, the review and publish gates, the student view, submit, grade, teacher feedback,
  mastery, history, reports, interventions, schedule, adaptive quizzes, and cross-school denial.
- **Fixed during P8:** mastery and intervention IDs were stamped to the second, so two
  recomputes in the same second collided. They now carry a random suffix.
