# Operation Convergence — Final Integration API & Codex Handoff

**Branch**: `feature/convergence-final-integration` (branched from baseline `38601889bef8412336e95158d44495b362275dac`)
**Production Status**: **HOLD**
**External Paid API Calls**: `0`

---

## 1. Unified Three-Engine Studio API (SQLite-Persistent, Role-Gated)

Launch command (CPU-only, `0%` GPU, zero external network calls):

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
& "D:\workshop\vce-math-intelligence\engine\.venv\Scripts\uvicorn.exe" mie.convergence.studio_server:app --app-dir "D:\workshop\vce-math-intelligence\engine\src" --host 127.0.0.1 --port 8788
```

### Enforced 4-State Lifecycle (SQLite: `STUDIO_DB_PATH` or `docs/deliverables/studio_exports/studio_state.sqlite`)

`generated` → `mathematically_verified` → `teacher_reviewed` → `published`

| Method & Path | Role | Description |
|---|---|---|
| `GET /api/tracks` | Any | Lists all 6 tracks + live TITAN `apex3-dev` priors |
| `POST /api/generate` | Any | Generates `ExamIR`, runs Z3 SMT + Math-Verify + `obligation_id` bound verification, persists to SQLite |
| `POST /api/edit` | `x-role: teacher` (`403` otherwise) | Edits question stem; **bumps `content_version`, marks `unverified`, clears session `reviewed=False`** |
| `POST /api/review` | `x-role: teacher` (`403` otherwise) | Records teacher approvals; hard-blocks `failed` (and `unverified` when `require_all_verified=true`) |
| `POST /api/publish` | `x-role: teacher` (`403` otherwise) | Returns **`409 Conflict`** if not reviewed; publishes via ATHENA PyMuPDF + `examiner_verify.solve_pdf()` answer comparison; records SHA-256 hashes & `complete_exam` / `exam_status` |
| `POST /api/evaluate_submission` | Any | Grades a student answer via HuggingFace `Math-Verify 0.9.0` and persists attempt in SQLite |
| `GET /api/audit/{session_id}` | Any | Returns durable SQLite session state & immutable `review_events` trail |
| `GET /api/export_numbas/{session_id}` | Any | Exports Numbas `.exam` JSON (Apache-2.0 schema compatible) |
| `GET /api/download/{session_id}/{student\|teacher}` | Any | Streams published Student or Teacher PDF |

---

## 2. Open-Source Engine Integration & License Status

| Engine | Version | License | Runtime Status |
|---|---|---|---|
| `Z3Prover/z3` (`z3-solver`) | `5.5.0.0` | MIT | **Integrated & running** (strict `obligation_id` binding) |
| `huggingface/Math-Verify` | `0.9.0` | Apache-2.0 | **Integrated & running** (answer binding + student grading) |
| `numbas/Numbas` exporter | Schema v2 | Apache-2.0 | **Exported & Node.js verified** (`vce_sm_practice.numbas.exam.json`: `10Q, 10 parts, 21m`) |
| `Maxima` (`MaximaTeam.Maxima`) | `5.49.0` | GPLv2 (external CLI only) | **Adapter ready; installer awaiting UAC approval** (`0x800704c7` in headless run) |

### Single Consolidated Approval Needed (Local Maxima Install)
```powershell
winget install --id MaximaTeam.Maxima --location "D:\workshop\vce-tools\maxima" --accept-package-agreements --accept-source-agreements
```

---

## 3. Verified Controlled Experiments

- **Controlled TITAN-Prior Ablation** (`bench_convergence_final_integration.py`):
  - `figure_rate=0.05` → `1/10` generated plots
  - `figure_rate=0.20` → `2/10` generated plots
  - `figure_rate=0.35` → `3/10` generated plots
- **Numbas Export + Node.js Validation**: `vce_sm_practice.numbas.exam.json` → `{'status': 'verified', 'questions': 10, 'parts': 10, 'total_marks': 21}`.
- **Persistent Lifecycle & Role Tests** (`test_convergence_final_integration.py`):
  - `x-role: student` blocked with **`403`** on `/api/edit`, `/api/review`, `/api/publish`.
  - Publish before review blocked with **`409`**.
  - Edit after review resets `reviewed=False` and bumps `content_version=2` → publish blocked with **`409`**.
  - SHA-256 PDF hashes recorded in SQLite `published_artifacts`.

---

## 4. Known Gaps Before Lifting HOLD

1. **Maxima live benchmark**: blocked on Windows UAC approval (`0x800704c7`).
2. **Independent teacher review & external math audit**: required before promoting any generated MM1/MM2/SM/K–12 exam to student production.
3. **Full Specialist / K–12 multi-section blueprints**: expand beyond 10-question practice papers after MM1/MM2 teacher sign-off.
