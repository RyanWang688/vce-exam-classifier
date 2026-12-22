# ADR-0016 — Autonomous teaching system: AI authoring, full examinations, handwritten marking, knowledge states

Status: accepted for development · Production: **HOLD** · Date: 2026-12-22 · Baseline 0e08304

## Context

OLYMPUS had a template item generator (288 of 288 items repeat one structure per domain), typed submissions only,
a Beta mastery model, an adaptive quiz assembler and period reports. The directive asks for original AI authoring,
complete VCE Methods examinations, handwritten paper answers and a longitudinal teaching loop, without a new
engine or a competing platform, and without lowering any quality gate.

## Decisions

1. **One gateway, task-level routing** (`gateway/tasks.py`). Each task has a route: provider, model, effort and
   token limit, and can be overridden with `OLYMPUS_ROUTES`. Replies must be strict JSON against a schema
   (`output_config.format`), then validated locally. The ledger records task, prompt version, model, tokens,
   cost, latency and the request hash. Anthropic is live through the official SDK. The OpenAI (Responses API)
   and Gemini (google-genai) adapters use those providers' official SDKs. They are disabled until a credential
   is configured, and their contract is untested. Learner data needs a consent envelope; only
   `generated_original` content goes out without one.
2. **Authoring loop** (`authoring/`): author → verify → independent solve → review → revise (at most 2
   revisions).
   - The author writes hidden definitions, CAS assertions, a SymPy key and a `check` expression per part.
   - The verifier recomputes every key with a whitelisted SymPy namespace and checks that the grader can read
     the display answer and that it equals the key. It also checks marks and rubric sums, MC uniqueness,
     typesetting and figures.
   - An independent solver sees only the student view, never keys or generation parameters.
   - A reviewer checks curriculum, technology fit, ambiguity and answer leaks.
   - Show-that and explain parts are `TEACHER_REVIEW_PARTS`, never auto-accepted. Every attempt is appended to
     `attempts.jsonl`; failures are never deleted.
3. **Examinations** (`authoring/exam.py`) follow the TITAN blueprint:
   - Exam 1: 40 marks, technology-free, questions of 3,4,4,4,5,6,6,8 marks.
   - Exam 2: 20 one-mark MC questions plus 10, 11, 12, 13 and 14-mark extended-response questions.
   - A rejected slot is regenerated, never dropped, and an exam is complete only when every slot is filled.
   - The press (`render.py`, Typst) produces student and teacher editions, figures drawn from the verified
     definitions, an OLYMPUS-written formula sheet and an MC answer sheet.
4. **Handwriting** (`handwriting/`):
   - Originals are content-addressed. PDFs are split into pages.
   - A vision reader transcribes exactly and never solves. It records line confidences, crossed-out lines and
     regions.
   - A part whose final answer cannot be read reliably is *withheld*: no machine mark, and the marks stay
     pending for the teacher.
   - Teacher corrections are versioned (the history keeps the replaced reading) and are regraded on a new
     submission that supersedes the old one.
   - Real pages leave only with processing consent, pseudonymised and with the name band blanked.
5. **Marking**:
   - The CAS grader decides final answers.
   - A model applies the item's own rubric for method marks (`grading/step_assist.py`). Every awarded criterion
     must quote the student's line. It can never award an answer mark the CAS refused, and parts without a
     machine key get suggestions only.
   - Diagnosis (`grading/diagnosis.py`) proposes up to three causes, each with a quoted evidence line, or
     `undetermined` with a follow-up.
6. **Knowledge states** (`mastery/states.py`): pending grading, insufficient evidence, mastered, regressed,
   needs reinforcement and learning.
   - *Mastered* requires correct work on two different question structures, so one template repeated cannot
     prove mastery.
   - Unanswered or unreadable work is never evidence of weakness.
7. **Builder** (`adaptive/builder.py`): one service for daily, class, weekly, monthly, term, annual and mock
   assessments.
   - The teacher sets the common count and the personal count.
   - Personal items target weak or regressed nodes, then recurring errors, then probes, and they avoid
     structures the student has already met.
   - Common and personal blocks are kept apart for class comparison.
8. **Reports**: a per-sitting Student Assessment Report (`reports/assessment_report.py`), plus the existing
   period reports. Pending marks are never counted as lost, and every statement links to evidence ids.

## Rejected alternatives

- More regex grading as the main route: rejected. Rules stay a fallback, and grader fixes are limited to real
  defects with regression tests (e.g. points whose coordinates contain brackets).
- Fine-tuning before launch: not a prerequisite. The export format is defined in `TRAINING-DATA-EXPORT.md`, and
  nothing leaves without explicit consent.

## Consequences

- Every AI-authored item and examination is a draft until a teacher certifies it, including its difficulty. With
  no teacher available, the products are frozen and a review package is produced.
- Acceptance uses simulated students and synthetic handwriting, labelled as such everywhere. Real-handwriting
  accuracy is not yet measured, and Production stays on HOLD.
