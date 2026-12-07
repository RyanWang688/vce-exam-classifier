# Pedagogical Intelligence Engine

Run from the repository root with Python 3.12+.

```powershell
$env:PYTHONPATH = (Resolve-Path pie/src).Path
python -B -m vce_pie --skill chain-rule
python -B -m unittest discover -s pie/tests -v
```

To install the independent package into a Python environment, run `python -m pip install ./pie`. The curriculum JSON contains a six-skill VCE Mathematical Methods development slice. Technology settings are practice policies. Difficulty values are provisional.
