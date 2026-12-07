# Pedagogical Intelligence Engine

Run from the repository root with Python 3.12+. The curriculum and teaching IR package is independently installable.

```powershell
python -m pip install ./pie
python -m vce_pie --skill chain-rule
```

To reproduce the full development batch, use an environment with the local MIE package from commit `44367ad1d3711cd0e164f1b3ff8f007f0184808e`. The commands below use the existing MIE environment in read-only mode. Set `$miePython` to its Python executable. The math integration test is skipped in a standard Python environment without MIE.

```powershell
$env:PYTHONPATH = (Resolve-Path pie/src).Path
& $miePython -B -m unittest discover -s pie/tests -v
& $miePython -B -X utf8 -m vce_pie --review-batch
& $miePython -B -X utf8 -m vce_pie --review-batch --skill solve-quadratic --level 9
```

The catalogue is a 30-question development sample. Technology settings are practice policies. Difficulty, learning objectives, and step marking await external teacher evaluation. Production admission is on hold.
