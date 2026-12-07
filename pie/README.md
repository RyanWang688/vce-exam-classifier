# Pedagogical Intelligence Engine

Run from the repository root with Python 3.12+. Install the independent curriculum package with `python -m pip install ./pie`. Run `python -m vce_pie --skill chain-rule` to query the legacy graph.

For strict P-III checks, run the launcher using a Python environment with the MIE runtime dependencies. The launcher reads the pinned MIE source from a local Git database and leaves that worktree alone. The runtime must be able to import MIE's dependencies. In the following example, `$mieRepo` is the local MIE worktree, and `$miePython` points to that environment's Python executable.

```powershell
& $miePython -B pie/tools/verify.py $mieRepo
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie --review-batch
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.research metrics
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.research generate tangent-line --cognitive-target connect-prior-result
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.research solve <absolute-student-text-path>
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.research exam student
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.research exam teacher
```

The solve command also accepts standard input. The research CLI includes `catalogue`, `blind-pack`, and `progressions`. It reports unsupported questions as blocked. The 30-question legacy regression and 128-question P-III cohort have separate evidence protocols.

The frozen curriculum locator index may be reproduced with `python -B pie/tools/index_study_design.py <local-official-docx>`. Its package data contain locators and authored descriptions. Exams, scoring and difficulty await external teacher assessment. Production HOLD.
