"""Process-isolated subprocess verification sandbox with OS resource caps and hard timeouts."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import multiprocessing as mp
import os
import queue
import sys
import threading
import time
from typing import Any

from mie.data.schemas import CanonicalQuestion, VerificationEpistemicStatus
from mie.math_engine.latex_parser import UnsafeMathInputError
from mie.math_engine.verifier import MathVerificationEngine, VerificationResult


def _apply_os_resource_limits(max_memory_mb: int) -> bool:  # pragma: no cover - executes strictly in spawned child worker
    """Apply recursion, CPU, and virtual/commit memory limits inside isolated worker process."""
    sys.setrecursionlimit(600)
    limit_bytes = max(64, max_memory_mb) * 1024 * 1024
    if os.name == "posix":  # pragma: no cover - POSIX branch
        try:
            import resource

            resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
            resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
            return True
        except Exception:
            return False

    if os.name == "nt":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            kernel32.CreateJobObjectW.restype = wintypes.HANDLE
            kernel32.GetCurrentProcess.argtypes = []
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            kernel32.SetInformationJobObject.restype = wintypes.BOOL
            kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

            class _BasicLimitInfo(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class _IoCounters(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_uint64),
                    ("WriteOperationCount", ctypes.c_uint64),
                    ("OtherOperationCount", ctypes.c_uint64),
                    ("ReadTransferCount", ctypes.c_uint64),
                    ("WriteTransferCount", ctypes.c_uint64),
                    ("OtherTransferCount", ctypes.c_uint64),
                ]

            class _ExtendedLimitInfo(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _BasicLimitInfo),
                    ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            job = kernel32.CreateJobObjectW(None, None)
            if not job:
                return False
            info = _ExtendedLimitInfo()
            info.BasicLimitInformation.LimitFlags = 0x100 | 0x2000  # PROCESS_MEMORY | KILL_ON_JOB_CLOSE
            info.ProcessMemoryLimit = limit_bytes
            ok_set = kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            ok_assign = kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()) if ok_set else 0
            return bool(ok_set and ok_assign)
        except Exception:
            return False
    return False


def _sandbox_worker(
    req_q: mp.Queue[Any],
    resp_q: mp.Queue[Any],
    max_memory_mb: int = 512,
    apply_os_limits: bool = True,
) -> None:
    """Isolated worker process running MathVerificationEngine under OS limits."""
    limits_ok = _apply_os_resource_limits(max_memory_mb) if apply_os_limits else False
    engine = MathVerificationEngine()
    resp_q.put(("ready", limits_ok))
    while True:
        try:
            item = req_q.get()
        except Exception:
            break
        if item is None:
            break
        method_name, args, kwargs = item
        try:
            if method_name == "verify_question_package":
                args = (CanonicalQuestion.model_validate(args[0]),)
            res: VerificationResult = getattr(engine, method_name)(*args, **kwargs)
            resp_q.put(("ok", res.model_dump(mode="json")))
        except UnsafeMathInputError as exc:
            resp_q.put(("unsafe", str(exc)))
        except Exception as exc:
            resp_q.put(("err", f"{type(exc).__name__}: {exc}"))


class SandboxedMathVerifier:
    """Runs math verification in a spawn-isolated worker process with OS caps & timeout recycle."""

    def __init__(
        self,
        *,
        timeout_sec: float = 1.5,
        startup_timeout_sec: float = 15.0,
        max_memory_mb: int = 512,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.startup_timeout_sec = startup_timeout_sec
        self.max_memory_mb = max_memory_mb
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc: Any = None
        self._req_q: mp.Queue[Any] | None = None
        self._resp_q: mp.Queue[Any] | None = None
        self.timeout_count = 0
        self.recycle_count = 0
        self.os_limits_active = False

    def _ensure_worker(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            return
        self._terminate_worker()
        self._req_q = self._ctx.Queue()
        self._resp_q = self._ctx.Queue()
        self._proc = self._ctx.Process(
            target=_sandbox_worker,
            args=(self._req_q, self._resp_q, self.max_memory_mb),
            daemon=True,
        )
        self._proc.start()
        ready_tag, limits_ok = self._resp_q.get(timeout=self.startup_timeout_sec)
        if ready_tag != "ready":
            raise RuntimeError("Sandbox worker failed startup handshake")
        self.os_limits_active = bool(limits_ok)

    def _terminate_worker(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.is_alive():
                    self._proc.terminate()
                self._proc.join(timeout=0.3)
            except Exception:
                pass
            self._proc = None
        for q in (self._req_q, self._resp_q):
            if q is not None:
                try:
                    q.close()
                    q.cancel_join_thread()
                except Exception:
                    pass
        self._req_q = None
        self._resp_q = None

    def _call(
        self,
        method_name: str,
        *args: Any,
        timeout_sec: float | None = None,
        **kwargs: Any,
    ) -> VerificationResult:
        eff_timeout = self.timeout_sec if timeout_sec is None else timeout_sec
        t0 = time.perf_counter()
        with self._lock:
            self._ensure_worker()
            assert self._req_q is not None and self._resp_q is not None
            self._req_q.put((method_name, args, kwargs))
            try:
                status, payload = self._resp_q.get(timeout=eff_timeout)
            except queue.Empty:
                self.timeout_count += 1
                self.recycle_count += 1
                self._terminate_worker()
                return VerificationResult(
                    status=VerificationEpistemicStatus.UNVERIFIABLE,
                    confidence=0.0,
                    proof_trace=[f"verification_timeout_after_{eff_timeout:.2f}s"],
                    domain_checked="sandbox_isolated",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
            except Exception as exc:
                self.recycle_count += 1
                self._terminate_worker()
                return VerificationResult(
                    status=VerificationEpistemicStatus.UNVERIFIABLE,
                    confidence=0.0,
                    proof_trace=[f"sandbox_worker_error: {exc}"],
                    domain_checked="sandbox_isolated",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )

        if status == "ok":
            return VerificationResult.model_validate(payload)
        if status == "unsafe":
            raise UnsafeMathInputError(str(payload))
        return VerificationResult(
            status=VerificationEpistemicStatus.UNVERIFIABLE,
            confidence=0.0,
            proof_trace=[str(payload)],
            domain_checked="sandbox_isolated",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )

    def verify_equivalence(
        self,
        expr_a_raw: str,
        expr_b_raw: str,
        *,
        var_name: str = "x",
        positive_assumptions: bool = False,
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_equivalence",
            expr_a_raw,
            expr_b_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
            positive_assumptions=positive_assumptions,
        )

    def verify_derivative(
        self, f_raw: str, df_raw: str, *, var_name: str = "x", timeout_sec: float | None = None
    ) -> VerificationResult:
        return self._call("verify_derivative", f_raw, df_raw, timeout_sec=timeout_sec, var_name=var_name)

    def verify_antiderivative(
        self,
        integrand_raw: str,
        candidate_raw: str,
        *,
        var_name: str = "x",
        domain_raw: str | None = None,
        positive_assumptions: bool = False,
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_antiderivative",
            integrand_raw,
            candidate_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
            domain_raw=domain_raw,
            positive_assumptions=positive_assumptions,
        )

    def verify_definite_integral(
        self,
        f_raw: str,
        lo_raw: str,
        hi_raw: str,
        candidate_raw: str,
        *,
        var_name: str = "x",
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_definite_integral",
            f_raw,
            lo_raw,
            hi_raw,
            candidate_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
        )

    def verify_solution_set(
        self,
        equation_or_ineq_raw: str,
        candidate_set_raw: str,
        *,
        var_name: str = "x",
        domain_raw: str | None = None,
        complex_domain: bool = False,
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_solution_set",
            equation_or_ineq_raw,
            candidate_set_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
            domain_raw=domain_raw,
            complex_domain=complex_domain,
        )

    def verify_continuous_pdf(
        self,
        pdf_raw: str,
        lower_raw: str,
        upper_raw: str,
        *,
        var_name: str = "x",
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_continuous_pdf",
            pdf_raw,
            lower_raw,
            upper_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
        )

    def verify_piecewise_continuity(
        self,
        pw_raw: str,
        knot_raw: str,
        *,
        var_name: str = "x",
        check_differentiable: bool = False,
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_piecewise_continuity",
            pw_raw,
            knot_raw,
            timeout_sec=timeout_sec,
            var_name=var_name,
            check_differentiable=check_differentiable,
        )

    def verify_domain_range(
        self,
        func_raw: str,
        *,
        expected_domain_raw: str | None = None,
        expected_range_raw: str | None = None,
        given_domain_raw: str | None = None,
        var_name: str = "x",
        timeout_sec: float | None = None,
    ) -> VerificationResult:
        return self._call(
            "verify_domain_range",
            func_raw,
            timeout_sec=timeout_sec,
            expected_domain_raw=expected_domain_raw,
            expected_range_raw=expected_range_raw,
            given_domain_raw=given_domain_raw,
            var_name=var_name,
        )

    def verify_question_package(
        self, q: CanonicalQuestion, *, timeout_sec: float | None = None
    ) -> VerificationResult:
        return self._call(
            "verify_question_package",
            q.model_dump(mode="json"),
            timeout_sec=timeout_sec,
        )

    def close(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.is_alive() and self._req_q is not None:
                try:
                    self._req_q.put(None)
                    self._proc.join(timeout=0.5)
                except Exception:
                    pass
            self._terminate_worker()

    def __enter__(self) -> SandboxedMathVerifier:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
