# ADR-0002 — Learner data core (P2)

Status: accepted for development · Production: HOLD · Branch `feature/olympus-unified-adaptive-platform`

## Decision

The Student Intelligence entities live in `olympus_platform/learner`. It is one SQLite store with
versioned migrations, pydantic models (`extra=forbid`, frozen), and access rules enforced inside
the store rather than by callers. SQLite fits a single-school pilot and keeps the platform
offline-capable. The store API is the seam for a later server database.

Entities (`models.py`): StudentProfile (+Consent), CurriculumNode, Assessment, Question,
QuestionPart (+Rubric), StudentSubmission (+PartResponse, WorkingStep), MarkingEvidence,
ErrorDiagnosis, MasteryEstimate, InterventionPlan, LearningReport.

## Enforced rules (`store.py`, tested in `olympus_platform/tests/test_learner.py`, 16 tests)

| rule | mechanism |
|---|---|
| tenant isolation | every record carries `school_id`; every call takes an `Actor`; cross-school access is refused for all roles |
| class scope | a teacher reads only students sharing one of the teacher's classes; a student reads only their own records |
| marking secrecy | the student view strips `rubric`, `solution` and `verification`; a student sees an assessment only if it is PUBLISHED *and* assigned to them |
| teacher authorisation | publishing requires REVIEWED, a teacher, an explicit acknowledgement of every part that is not machine-verified, and a written reason. Provisional marks, diagnoses, unapproved interventions and unreleased reports are hidden from students. A report must be TEACHER_APPROVED before it is RELEASED. |
| Production HOLD | assignments and report releases reach only students labelled `kind=virtual` |
| immutability | SQLite triggers: submissions cannot be updated; no record can be deleted (records are retired instead); audit events cannot be updated or deleted. A resubmission is a new record with `supersedes`. |
| audit | every write appends a SHA-256 hash-chained event (actor, role, action, payload hash); `verify_audit()` recomputes the chain |
| privacy | consent starts at the private default (`external_model_processing=false`, `external_training=false`) and is changed only by a teacher or admin with a documented source. `external_payload()` is the only exit for learner data: it checks consent, sends a keyed pseudonym (HMAC, store-local key) and refuses payloads containing the student's name. |

## Imports

- **Curriculum.** `importers.curriculum_nodes()` takes the 121 MM Study Design nodes from TITAN
  `get_curriculum`, each keeping its source document hash. The import is idempotent.
- **Assessments.** `importers.assessments_from_bundle()` turns each paper of a sealed OLYMPUS
  bundle into a DRAFT/HOLD Assessment.
  - Per-part verification comes from the bundle's independent-solve decisions: `MATCH` →
    verified, `MANUAL` → manual, otherwise unverified.
  - Dependencies come from ATHENA's prerequisites.
  - Curriculum nodes and skills come from the new TITAN capability `classify_item`.
  - MC options are rendered to text.
- **Smoke test.** Importing the live unified run (seed 401) gave MM-1 (40 marks, 8 questions)
  and MM-2 (80 marks, 25 questions), with 158 audit events and a verified chain.

## TITAN `classify_item` (new capability)

`classify_item` labels a new question with the same frozen rules that labelled the corpus: vocab
objects, tasks and cues, the `corpus.cognitive` flags, and object-overlap curriculum mapping.
Platform items and historical evidence therefore share one vocabulary. Wording is never echoed
(`stem` was added to the redaction list). Labels are rule-derived, medium or low confidence;
an unmapped part is flagged `unmapped_needs_teacher`.

**Known weakness.** Mapping uses object overlap only: an "average value" MC item with a
polynomial maps to AOS1 rather than to Calculus. Mastery (P4) must weight these labels by their
confidence and let teacher corrections win.
