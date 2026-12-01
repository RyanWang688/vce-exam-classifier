"""Process-isolated subprocess verification sandbox with hard wall-clock timeouts."""

from __future__ import annotations

import multiprocessing as mp
import queue
import threading
import time
from typing import Any

from mie.data.schemas import CanonicalQuestion, VerificationEpistemicStatus
from mie.math_engine.verifier import MathVerificationEngine, VerificationResult


def _sandbox_worker(req_q: mp.Queue[Any], resp_q: mp.Queue[Any]) -> None:
    """Isolated worker process running MathVerificationEngine."""
    engine = MathVerificationEngine()
    resp_q.put(("ready", True))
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
        except Exception as exc:
            resp_q.put(("err", f"{type(exc).__name__}: {exc}"))


class SandboxedMathVerifier:
    """Runs math verification in a spawn-isolated worker process and recycles on timeout."""

    def __init__(self, *, timeout_sec: float = 1.5, startup_timeout_sec: float = 15.0) -> None:
        self.timeout_sec = timeout_sec
        self.startup_timeout_sec = startup_timeout_sec
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc: Any = None
        self._req_q: mp.Queue[Any] | None = None
        self._resp_q: mp.Queue[Any] | None = None
        self.timeout_count = 0
        self.recycle_count = 0

    def _ensure_worker(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            return
        self._terminate_worker()
        self._req_q = self._ctx.Queue()
        self._resp_q = self._ctx.Queue()
        self._proc = self._ctx.Process(
            target=_sandbox_worker,
            args=(self._req_q, self._resp_q),
            daemon=True,
        )
        self._proc.start()
        ready_tag, _ = self._resp_q.get(timeout=self.startup_timeout_sec)
        if ready_tag != "ready":
            raise RuntimeError("Sandbox worker failed startup handshake")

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
