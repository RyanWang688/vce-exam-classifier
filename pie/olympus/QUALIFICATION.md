# Methods qualification interface

Internal local service only. Production HOLD. Preserve all earlier runs. Do not send a teacher directory to a solver.

### Startup on the registered Windows research host

Use start.cmd directly. It prints a new local teacher token and starts the service at http://127.0.0.1:8771/olympus . The teacher account local already has the five review jobs. Run only one server per database. Tokens give local operator access and must stay private. This is not a public authentication service.

The qualification profile requires versioned Git objects from feature/titan-exam-intelligence and feature/convergence-final-integration plus the authorized e121f5d ATHENA checkout and the CC1 gate. The runner checks the source hashes and archive contents against the pin. No fallback. In the historical profile use the old scripts only for regression. The local registry, SQLite job store and generated documents must stay outside the Git tree under %LOCALAPPDATA%/ATHENA-Olympus. The original corpus contract still applies. Independent workers receive anonymous student bytes over stdin only.

From the project root, using PowerShell with uv available, run the following once to reproduce all 15 prints and the five independent checks under a new name. The installed environment uses Python 3.13.18 and qualification-requirements.txt. On a fresh host after restoring the authorized research prerequisites, append -Install only when Methods-Q1-runtime does not exist. The recorded host already has it. The install step does not provision corpus rights. Earlier test archives are needed only for historical regressions.

```powershell
git fetch origin feature/titan-exam-intelligence feature/convergence-final-integration
.\pie\olympus\qualify.ps1 -Run MethodsReplay01
.\pie\olympus\start.cmd
```

The separate commands are start.cmd cohort RUN, start.cmd export RUN NEW_OUTPUT, and start.cmd intake RUN. Intake binds the exact immutable qualification to the local teacher queue. Repeating it with identical content is idempotent. The script stops on errors, preserves runs and never promotes them. Reprints are development data. A new blind experiment requires a new protocol and new seeds. Lock details live in [qualification.json](qualification.json). Local reports are in Final-Q1 and Methods-5549. The five [JSON Schemas](contracts-v1) describe the QuestionIR adapters, teacher side, exam specifications, evidence and anonymous student wire format. The student schema narrows the native model to reject extras.

### Local HTTP adapter

POST /api/olympus/v2 with Content-Type application/json, Authorization Bearer TOKEN and Origin http://127.0.0.1:8771 . Use exactly that loopback host. Requests contain action and args. Poll list for completion. An interrupted running job becomes FAILED on recovery. Retry creates a new attempt folder. A repeated request by the same teacher with unchanged code returns the existing job. Use a distinct seed or variant for a new examination.

```json
{"action":"generate","args":{"domain":"rates","seed":401,"variant":0,"focus":"sin","difficulty":"stretch"}}
```

|Action|Arguments and effect|
|---|---|
|generate|Methods pair. domain rates or proportions. focus mixed, sin, cos or power. difficulty standard, foundation or stretch. Integer seed and variant 0–9999. The target guides planning without promising achieved difficulty.|
|list, detail, retry|Empty args for list. Supply id for the others. detail supplies the current binding, slots and evidence.|
|artifact|id and name exam1-student, exam2-student, exam1-teacher, exam2-teacher, reference or response. Returns PDF bytes after hash check.|
|exchange|id and paper 1 or 2. Author-only QuestionIR envelope.|
|bundle|id and binding. Hash-bound pair with locked versions and independent coverage.|
|item_review|id, binding, slot, decision ACCEPT / REVISE / COMMENT, note. ACCEPT is editorial only.|
|review|id, binding, decision COMMENT or REJECTED, note.|
|replace|id, binding, slot A1–A20 or B4, nonce 1–9999. New child job. Verify exactly one question changed. A no-op fails. Derive siblings from the same original. Other written slots and chained replacements are unsupported.|
|grade|Teacher trial only. Supply id, binding, slot A1–A20 and value A–E. Server chooses the answer expression and registry, verifies the returned obligation and records the result. No unrestricted expression input, written auto-grading or student assignment.|
|assignments|Student role sees an empty list during HOLD. No access to author data. approve, publish and assign are denied.|

Job ID, binding and proof registry must all match. A stale binding or invalid request returns 422. Unauthorized routes return 403. Persisted feedback belongs to the selected version. No new version inherits an old approval. The teacher interface currently accepts a fixed Methods pair and structured controls. No claims of arbitrary natural-language generation.

### Engineering reproduction

Ruff runs on pie/olympus. Run historical OLYMPUS_FULL=1 unittest discovery with the archived publishing runtime and no OLYMPUS_PROFILE. For the new integration run from pie/olympus with PYTHONPATH set to absolute pie/src, OLYMPUS_AUTHOR set to the authorized checkout and OLYMPUS_PROFILE=qualification. Run the pinned interpreter with -B -m unittest test_qualification. It requires Final-Q1 and uses separate job folders. The archive test never updates a previous prediction. Coverage combines distinct data files from the historical run, the qualification batch, local HTTP, isolated worker tracing, export, intake and the fresh deployment replay, scoped to pie/olympus Python excluding tests. See [the frozen results](../../docs/pie/reports/OLYMPUS_FINAL_QUALIFICATION.md).

### Generator design references

Reuse the existing NEXUS synthesis and registry rather than installing competing CAS stacks. [STACK](https://docs.stack-assessment.org/en/Authoring/Variables/) informed separation of authored variables from response tests. [Numbas](https://docs.numbas.org.uk/en/heads/queues/question/parts/reference.html) informed dependency-aware part review. [PrairieLearn](https://docs.prairielearn.com/question/server/) informed reproducible per-variant generation. [DeepMind mathematics_dataset](https://github.com/google-deepmind/mathematics_dataset/blob/master/README.md) informed composition of operations across tasks. These are design references. No third-party exam material or teacher answers are embedded.
