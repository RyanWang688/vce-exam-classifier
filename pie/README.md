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

## Prometheus

Run these in the strict MIE launcher. Its working directory is the PIE package root, so pass an absolute path for any user-provided file.

```powershell
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus metrics tests/fixtures/prometheus-C1.json
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus generate $jsonRequest
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus solve $studentText
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus catalogue
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus blind
```

Example request JSON:

```json
{"goals": ["compose", "domain", "parameter"], "seed": 8, "min_steps": 3, "alternatives": 2}
```

For the two local examination PDFs, use Typst 0.15.2. Install it in the MIE runtime or into a dedicated directory and pass that directory via `--runtime`.

```powershell
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.prometheus.publication $absoluteOutputDirectory
```

Publication is deterministic. The mathematical tests and core do not need Typst. The examination has research status pending external review.

## ORACLE

ORACLE uses the official VCAA Mathematical Methods records in the frozen Split v4 Dev set. Supply the authenticated TITAN base74 bank. The loader resolves only individual allowlisted paper files. The local ledger and the original-page review index belong outside the repository.

```powershell
$split = (Resolve-Path tools/corpus/split-2026-12-01-v4.json).Path
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.oracle --split $split --bank $titanBase74 --local-ledger $privateLedger
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.oracle --split $split --bank $titanBase74 --comparison
& $miePython -B pie/tools/verify.py $mieRepo -m vce_pie.oracle.pilot $split $titanBase74 $originalCorpusRoots $privateReviewIndex
```

The first command prints aggregate counts, including role exclusions. The PDF pilot index verifies the individual official source digests. The comparison command tests the two authored figure/table cases and screens only local Dev text. Neither command requires an external network or model API.
