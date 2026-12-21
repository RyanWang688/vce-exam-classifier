# ADR-0006 — Scheduler, learning reports, interventions (P6)

Status: accepted for development · Production: HOLD

## Scheduler

- `plan_schedule` creates `ScheduleEntry` records: adaptive or diagnostic quizzes, a start date, a
  cadence and a count. Only a teacher can schedule, only for their own students.
- `run_due` runs as the system actor and drafts every due PLANNED entry *on the teacher's behalf*.
  The draft's `created_by` is the teacher, and the audit records the system actor.
- Drafts are **not published**: the teacher still reviews and publishes them.
- Running it again is idempotent: entries move PLANNED → DRAFTED.
- Generation requests from empty bank slots are returned for teacher approval.

## Reports

`build_report` drafts a weekly, monthly, annual or per-assessment `LearningReport` containing:
- activity counts;
- per-assessment results, with the **common and personal blocks reported separately**;
- abstained marks;
- mastery changes inside the window (from → to, level, interval, evidence IDs);
- the top misconceptions and the next focus nodes;
- an **evidence-quality** line: how many parts are still machine-provisional and how many are
  teacher-checked;
- fixed caveats.

The body names the student only by the store's keyed pseudonym. Students see a report only after
TEACHER_APPROVED → RELEASED. While on HOLD, reports are released only to virtual students
(ADR-0002).

## Interventions

`propose_interventions` takes the weakest nodes that have enough evidence (not_yet or emerging),
up to three. For each it gives targeted-practice actions keyed to that node's recurring
misconceptions, plus an adaptive-quiz action. Plans start PROPOSED and reach the student only
after the teacher approves them.

Tests: `olympus_platform/tests/test_reports.py` (3).
