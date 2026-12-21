# ADR-0001 · Unified three-engine baseline

Status: accepted · Owner: Claude (sole integration and architecture lead from this commit) · Production: **HOLD**

## 1. Frozen inputs (verified against `origin` on 2026-12-21)

| engine | branch | frozen commit | notes |
|---|---|---|---|
| TITAN (knowledge service) | `feature/titan-exam-intelligence` | `3329e291d642f3bc6dae098d92e4a45bc660ef24` | `titan-exam-intelligence/v1`, API 1.1.0, data `tki-6a8ea31066886d26`, code pin `98d6665` |
| NEXUS (ARCHIMEDES, math service) | `feature/convergence-final-integration` | `34417fbff414d15df1c5210ca0676e67e9c42ad1` | handoff of code baseline `b10ce19`; `nexus-math-service/v1`, `student-problem-input/v2` |
| OLYMPUS + ATHENA | `feature/olympus-system-integration` | `4ecc6538f0dacaab99378d3b42d1bfb5a3eca80a` | contains the ATHENA authorised tree `e121f5d` (`feature/pedagogical-intelligence-engine`) as an ancestor |
| platform base | `main` | `f27c020aa3177428a78c269735fc7f640f217cc4` | classifier, web question bank, Wix integration |

The unified branch `feature/olympus-unified-adaptive-platform` was created from `main` and merged each
engine with `--no-ff` after review, so every engine's history stays reachable. None of the
source branches, worktrees or frozen assets were changed.

**Review evidence used for the merge decision**

- All three branches are additive against `main`. They live in disjoint top-level trees: `titan_ki/`,
  `engine/` and `pie/`, plus `docs/` subfolders. No two branches change the same file except
  `.gitignore` and `AGENTS.md`; both conflicts were resolved by keeping both sides. Since the
  branch points, `main` has not touched `pie/` or `engine/`.
- No binaries, PDFs, databases or model weights are added. The largest blobs are TITAN derived data
  (`questions.json`, 14 MB), which is text-free by design.
- Tests on the merged tree:
  - TITAN: 24/24.
  - NEXUS core: 22/22. Requires `PYTHONUTF8=1`; under the Windows ANSI code page the Numbas test
    fails with `UnicodeEncodeError`. This is a known issue.
  - OLYMPUS `test_contract` and `test_evidence`: pass.
  - `test_faults`, `test_local` and `test_qualification` fail identically on the unmerged `4ecc653`,
    so the merge did not cause them (section 4).

## 2. Ownership after this ADR

| layer | location | owner | role |
|---|---|---|---|
| curriculum, exam evidence, blueprint, difficulty evidence, originality risk | `titan_ki/` | Claude | read-only versioned knowledge service |
| math kernel, CAS, proofs, independent solving, trusted grading, difficulty estimate | `engine/src/mie/{archimedes,service}` | Claude maintains; NEXUS (Gemini) only on assigned research tasks | the **only** authority for mathematical truth and marks |
| question authoring, figures, synthesis, publishing, PDF rebuild | `pie/src/vce_pie/oracle`, `pie/olympus/{compose,press,longform,choices,investigation}` | Claude | ATHENA |
| orchestration, evidence, persistence, teacher review | `pie/olympus/{pipeline,qualify,engines,worker,workbench,adapter}` | Claude | OLYMPUS |
| **new** learner platform (student intelligence, assessments, reports, AI gateway, API v1) | `platform/` (to be created) | Claude | single implementation for all subjects and all reporting periods |

## 3. Keep / migrate / deprecate

| item | decision | reason |
|---|---|---|
| `titan_ki/service.py`, `tei.py`, contract v1 | **keep** as the knowledge API | pinned, tested, data-versioned |
| TITAN legacy 12 capabilities | keep, served alongside v1 | callers still use them |
| `mie.service.math_service_v1` (8 entry points) | **keep**; the only math entry used by the platform | handoff names these as authoritative |
| `mie.{sapience,noesis,prometheus,…}` phase modules | **deprecate**, keep for audit/regression only | not production entry points (NEXUS handoff §1) |
| OLYMPUS `engines.py` git-archive engine loading | **keep** pattern, re-pin | locked, reproducible engine versions are a core safety property |
| OLYMPUS `ki_protocol.json` (TITAN `c0a6d3e`) | **deprecate** | superseded by `qualification.json`; this version drift was found in review |
| OLYMPUS `qualification.json` (TITAN `9a4711c`) | **migrate** to TITAN `3329e29` / `tki-6a8ea31066886d26` with a new acceptance record | never rewrite Q1 locks; new pins get new runs |
| `pie/olympus/student_v2.py` legacy scalar bridge path | **deprecate**; unified path becomes the default | legacy path drops structure (section 4, D3) |
| `workbench.py` SQLite (jobs, reviews, item_reviews, submissions) | **migrate** concepts into the platform store; keep the file format readable | it holds teacher review history; `submissions` here are teacher trial grades, never student data |
| `pie/tools/*` historic studios | keep, frozen | historic experiments |
| web bank (`index.html`, IndexedDB v3), Wix backend | **keep** as the existing teacher and student front ends | directive: reuse existing platforms; integrate via API v1 |
| Wix `aiStart/aiRun/aiPoll` (Gemini key) | **migrate** behind the AI gateway | one provider layer with audit, quotas and data-scope rules |
| three Python runtimes | **unify** to one lock: NEXUS `requirements.handoff.lock.txt` + `pillow` + `typst` | all 25 shared packages are pinned to identical versions; no conflicts |

## 4. Known defects carried into the baseline (fix order)

| id | defect | evidence | fix |
|---|---|---|---|
| D1 | version drift between engines | OLYMPUS pins TITAN `9a4711c` (qualification) and `c0a6d3e` (ki_protocol); NEXUS LOYO reads a TITAN data file by local path | one `platform/versions.lock.json` that every adapter checks; fail closed on mismatch |
| D2 | domain inheritance and global conditions | NEXUS intersects domains from instructions, context and stem. OLYMPUS sends `question_context=""` on the native path, and only regex-selected sentences go into `mathematical_expressions` | the platform builds the student input from structured QuestionIR fields (domain, conditions, parameters), never from prose splitting; regression tests on `where a > 0`-type conditions |
| D3 | figure evidence not actually passed | `student_v2.py:61-99` forwards only trace points or a discrete table. Labels, asymptotes, intercepts and `scale_status` are dropped outside `unified` mode | pass the full `VisualEvidenceInput` from the figure spec; the unified path becomes the default |
| D4 | final PDF verification insufficient | independent solving of final student PDFs: 0/120 (paper 401), 7/600 (five Q1 papers), 157/165 questions abstained | not hidden: the 120-mark acceptance stays open; solver coverage is a research track, and an abstention is never scored as correct |
| D5 | stale OLYMPUS tests | `test_local` and `test_faults` send requests without `focus` and `difficulty`, which `workbench.submit` now requires; `test_qualification` returns 422 / `KeyError` | update the tests to the current request contract and re-run against the author worktree |
| D6 | locale dependence | NEXUS Numbas test needs `PYTHONUTF8=1` | set UTF-8 mode in every launcher; add an explicit encoding |

## 5. Build order (each phase ends with real calls and tests, never mocks standing in for engines)

1. **P1 · Contracts and pins.** Unified runtime lock, `versions.lock.json`, adapters for TITAN,
   NEXUS and ATHENA that verify versions, fixes for D1, D2, D3, D5 and D6.
2. **P2 · Learner data core.** Versioned entities (StudentProfile, CurriculumNode, Assessment,
   Question, QuestionPart, StudentSubmission, WorkingStep, MarkingEvidence, ErrorDiagnosis,
   MasteryEstimate, InterventionPlan, LearningReport), SQLite with append-only audit, roles
   (student / teacher / admin) and tenant and class isolation.
3. **P3 · Grading and diagnosis.** NEXUS trusted grading from the server registry; step-level checks
   where NEXUS can decide; a fixed error taxonomy; abstain or route to the teacher otherwise.
4. **P4 · Mastery model.** Explainable evidence accumulation with recency weighting and an
   uncertainty interval. BKT and IRT are evaluated only once enough real data exists.
5. **P5 · Adaptive assessment builder.** Common plus personalised items. Personalised items pass
   NEXUS verification, TITAN scope and originality checks, and difficulty range checks. Common and
   personalised scores are stored and analysed separately. New students get a diagnostic quiz.
6. **P6 · Scheduler and reports.** One parameterised period service for weekly, monthly and annual
   reports. Every number traces to evidence rows; AI wording is labelled as such.
7. **P7 · AI gateway.** Provider interface (OpenAI, Anthropic, Gemini, local, future fine-tuned)
   with model, prompt and version records, costs and tokens, timeouts, structured-output
   validation and a data-scope policy. Default: off and no paid calls. Blind solving never sees
   author answers.
8. **P8 · API v1 and front-end hooks.** The twelve business endpoints, mapped onto existing
   OLYMPUS and web-bank flows.
9. **P9 · Acceptance.** A scripted end-to-end run with three labelled virtual students (all
   thirteen directive steps), plus the separate 120-mark Methods Exam 1 + 2 independent acceptance
   under pre-registration.

## 6. Data and safety rules (unchanged, binding on every phase)

- **Corpus and sealed material.** CC1 access goes only through `vce-corpus.cmd` under the TITAN
  role. Sealed sets and answer keys are never read, and roles are never borrowed.
- **External services.** No protected papers, CC1 objects, teacher keys, identifiable student work
  or blind-solving context go to external models. Paid calls are off unless explicitly authorised.
- **Student data.** Student records are never used for external model training without explicit
  authorisation. Retention periods and data minimisation are enforced in the platform store.
- **Publishing.** Nothing is published without teacher approval: questions, grades and formal
  reports stay unpublished until approved. Production stays on HOLD until independent acceptance.
- **Version control.** No force push. Engine source branches are frozen; changes happen only on the
  unified branch.

## 7. P1 results (contracts, pins, defects)

| id | status | change | evidence |
|---|---|---|---|
| D1 | fixed for the unified profile | `olympus_platform/versions.lock.json` is the single pin source for `OLYMPUS_PROFILE=unified`: TITAN `3329e29` / `tki-6a8ea31066886d26`, NEXUS and ATHENA from unified commit `b4b2033`, runtime lock hash. The profile has its own store (`studio-unified`) and launcher (`pie/olympus/start-unified.cmd`), and accepts bundle protocol `olympus-unified/1`. The Q1 `qualification.json` is unchanged. | real calls: TITAN acquisition returns the new data version; the NEXUS archive is prepared from `b4b2033` |
| D1b | fixed | Author rules no longer need the ATHENA corpus role, the ATHENA worktree, or the unmanaged `%LOCALAPPDATA%\athena-publishing-1` and `%TEMP%\athena-oracle-ii-runtime` search paths. The formula-sheet derivative rules are frozen in the lock and re-checked by ATHENA's own `Rules.audit()` at load. | `test_unified_p1.UnifiedLock` |
| D2 | fixed | NEXUS: a part's own domain qualifier is intersected with the inherited domain; an empty intersection fails closed with `domain_conflict`, and an unparsable qualifier makes that part abstain. OLYMPUS: condition capture now includes `<`, `>` and `≠`. | `engine/tests/test_unified_p1_defects.py`: the conflict case returned `solved` before the fix |
| D3 | fixed | Figure readback now forwards the y-intercept, x-intercepts, shading, notes and a scale status. The status is `to_scale` only for a vector readback measured against printed unit ticks, and the paper's own "not to scale" wins. | `test_unified_p1.FigureEvidence`; live run: 4 figures carried scale status, no contradiction |
| D5 | fixed | `test_local`, `test_faults`, `test_live` and `test_acceptance` send the current request contract. | `test_local` and `test_faults` pass |
| D6 | fixed | Production subprocess calls declare UTF-8. | NEXUS suite passes without `PYTHONUTF8` |
| runtime | done | One runtime from `olympus_platform/requirements.lock.txt`: 48 packages, Python 3.13.18. | TITAN 24/24, NEXUS 24/24, OLYMPUS contract, evidence, local, faults and unified tests pass |

**Live unified run** (`test_qualification.test_live`, seed 401, rates, sin, stretch): **passes** (195 s): generate, item review, trial grade, single-item replacement, student refused, approve/publish/assign refused, bundle sealed as `olympus-unified/1`, HOLD. The full
pipeline ran for real: TITAN priors, ATHENA authoring, NEXUS proofs, Typst PDFs, student-PDF
readback, independent solving and bundle seal.

**Independent solving is unchanged at 2/120** (two MC items matched; 31 abstained). P1 repairs
how evidence is passed; it does not improve the solver. D4 remains the main quality gap. Production: HOLD.
