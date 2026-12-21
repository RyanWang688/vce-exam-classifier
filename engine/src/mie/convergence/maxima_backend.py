"""External Maxima CAS CLI Adapter (GPLv2 subprocess isolation — zero GPL code linked).

Executes Maxima via `maxima.bat` / `maxima` in `--very-quiet --batch-string=...` mode.
If Maxima is not installed (or awaiting Windows UAC approval), cleanly reports
`status="unavailable"` without faking any result.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MaximaStatus = Literal["verified", "failed", "unverified", "unavailable"]

DEFAULT_MAXIMA_CANDIDATES: tuple[Path, ...] = (
    Path(os.environ.get("MAXIMA_BIN", "")),
    Path(r"D:\workshop\vce-tools\maxima\bin\maxima.bat"),
    Path(r"C:\maxima-5.49.0\bin\maxima.bat"),
    Path(r"C:\maxima-5.50.0\bin\maxima.bat"),
)


@dataclass(frozen=True)
class MaximaResult:
    name: str
    status: MaximaStatus
    output: str
    elapsed_ms: float
    binary: str = ""


def find_maxima_binary() -> str | None:
    """Locate an installed Maxima CLI executable on PATH or standard isolated install directories."""
    on_path = shutil.which("maxima") or shutil.which("maxima.bat")
    if on_path:
        return on_path
    for cand in DEFAULT_MAXIMA_CANDIDATES:
        if str(cand) and cand.is_file():
            return str(cand)
    return None


def run_maxima_batch(batch_expr: str, *, name: str = "maxima_eval", timeout_s: float = 5.0) -> MaximaResult:
    """Run a single Maxima expression batch safely with hard timeout."""
    binary = find_maxima_binary()
    if not binary:
        return MaximaResult(
            name=name,
            status="unavailable",
            output="Maxima binary not installed (run winget install MaximaTeam.Maxima with UAC approval).",
            elapsed_ms=0.0,
        )
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [binary, "--very-quiet", f"--batch-string={batch_expr}"],
            capture_output=True,
            text=True,
            encoding="utf-8",  # D6
            timeout=timeout_s,
            check=False,
        )
        ms = round((time.perf_counter() - t0) * 1000, 3)
        out = (proc.stdout or "").strip()
        if proc.returncode != 0:
            return MaximaResult(name=name, status="unverified", output=f"rc={proc.returncode}: {(proc.stderr or out)[:200]}", elapsed_ms=ms, binary=binary)
        return MaximaResult(name=name, status="unverified", output=out, elapsed_ms=ms, binary=binary)
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return MaximaResult(name=name, status="unverified", output=f"Maxima execution error: {exc}", elapsed_ms=ms, binary=binary)


def maxima_check_equiv(lhs_maxima: str, rhs_maxima: str, *, assumptions: tuple[str, ...] = ()) -> MaximaResult:
    """Check symbolic equality in Maxima using `is(equal(lhs, rhs))` with optional `assume(...)`."""
    assume_stmt = "".join(f"assume({a}); " for a in assumptions)
    batch = f"{assume_stmt}display2d:false; print(is(equal({lhs_maxima}, {rhs_maxima})));"
    res = run_maxima_batch(batch, name="maxima_alg_equiv")
    if res.status == "unavailable":
        return res
    lines = [ln.strip().lower() for ln in res.output.splitlines() if ln.strip()]
    if lines and lines[-1] == "true":
        return MaximaResult(res.name, "verified", "Maxima proved equal=true", res.elapsed_ms, res.binary)
    if lines and lines[-1] == "false":
        return MaximaResult(res.name, "failed", "Maxima proved equal=false", res.elapsed_ms, res.binary)
    return MaximaResult(res.name, "unverified", f"Maxima inconclusive: {res.output[:120]}", res.elapsed_ms, res.binary)
