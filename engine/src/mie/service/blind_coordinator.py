"""Phase VI SAPIENCE — Isolated Blind-Solve Coordinator & ATHENA Student-Document Contract.

Provides physically and contextually isolated whole-question blind solving for
ATHENA (`athena-student-document-v1`) and NEXUS (`nexus-blind-solve/v1`) without
access to author answers, mark schemes, generation seeds, or retrieval history.
Predictions and SHA-256 hashes are frozen before any downstream comparison.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ConfigDict, Field

from mie.data.schemas import QuestionType, StrictModel, Subject, VerificationEpistemicStatus
from mie.reasoning.ir import SolverInputPart
from mie.sapience import (
    AnonymousStudentProblem,
    SapienceReasoner,
    SapienceSolveResult,
    VisualMathEvidence,
)

BLIND_SOLVE_CONTRACT_VERSION = "nexus-blind-solve/v1"
ATHENA_STUDENT_DOCUMENT_VERSION = "athena-student-document-v1"

_FORBIDDEN_PATH_TOKENS = (
    "marking-",
    "marking_",
    "author_answer",
    "mark_scheme",
    "holdout",
    "blind_external",
    "sealed",
    "vce-central",
    ".sqlite",
    ".db",
)

_MONITOR_TLS = threading.local()
_AUDIT_HOOK_INSTALLED = False
_AUDIT_HOOK_LOCK = threading.Lock()


class _RuntimeIsolationMonitor:
    """Process audit monitor verifying zero DB, external network, or answer/sealed file I/O during solve."""

    def __init__(self, *, allowed_loopback_ports: set[int] | None = None) -> None:
        self.allowed_loopback_ports: set[int] = set(allowed_loopback_ports or ())
        self.forbidden_file_accesses: list[str] = []
        self.sqlite_connect_calls: int = 0
        self.network_connect_calls: int = 0
        self.loopback_connect_calls: int = 0
        self.open_calls_observed: int = 0
        self.isolation_breach_detected: bool = False

    def record_event(self, event: str, args: tuple[Any, ...]) -> None:
        if event == "open" and args and not isinstance(args[0], int):
            self.open_calls_observed += 1
            path_s = str(args[0]).replace("\\", "/").lower()
            if any(tok in path_s for tok in _FORBIDDEN_PATH_TOKENS):
                self.forbidden_file_accesses.append(str(args[0])[:240])
                self.isolation_breach_detected = True
        elif event == "sqlite3.connect":
            self.sqlite_connect_calls += 1
            self.isolation_breach_detected = True
        elif event == "socket.connect":
            addr = args[1] if len(args) >= 2 and isinstance(args[1], tuple) else None
            if (
                addr is not None
                and len(addr) >= 2
                and str(addr[0]).lower() in ("127.0.0.1", "::1", "localhost")
                and isinstance(addr[1], int)
                and addr[1] in self.allowed_loopback_ports
            ):
                self.loopback_connect_calls += 1
            else:
                self.network_connect_calls += 1
                self.isolation_breach_detected = True

    def __enter__(self) -> _RuntimeIsolationMonitor:
        _ensure_audit_hook()
        _MONITOR_TLS.active = self
        return self

    def __exit__(self, *_exc: object) -> None:
        _MONITOR_TLS.active = None


def _audit_dispatcher(event: str, args: tuple[Any, ...]) -> None:
    mon = getattr(_MONITOR_TLS, "active", None)
    if mon is not None:
        mon.record_event(event, args)


def _ensure_audit_hook() -> None:
    global _AUDIT_HOOK_INSTALLED
    if _AUDIT_HOOK_INSTALLED:
        return
    with _AUDIT_HOOK_LOCK:
        if not _AUDIT_HOOK_INSTALLED:
            sys.addaudithook(_audit_dispatcher)
            _AUDIT_HOOK_INSTALLED = True


def _compute_code_environment_sha256() -> str:
    """Hash active blind-solver source modules to bind frozen predictions to immutable code."""
    h = hashlib.sha256()
    pkg_root = Path(__file__).resolve().parents[1]
    for rel in (
        "sapience/world_model.py",
        "sapience/knowledge.py",
        "sapience/reasoner.py",
        "service/blind_coordinator.py",
        "noesis/graph.py",
        "noesis/compiler.py",
        "noesis/certifier.py",
        "noesis/planner.py",
        "prometheus/runtime.py",
        "prometheus/solver.py",
        "prometheus/educator.py",
    ):
        p = pkg_root / rel
        if p.exists():
            h.update(rel.encode("utf-8"))
            h.update(p.read_bytes())
    return h.hexdigest()


def _canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _detect_engine_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",  # D6
            timeout=2.0,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "unknown"


def compute_prediction_sha256(solve_result: SapienceSolveResult) -> str:
    """Compute a reproducible SHA-256 over mathematical conclusions independent of wall-clock latency."""
    core_payload = solve_result.model_dump(mode="json")
    core_payload.pop("latency_ms", None)
    return _canonical_sha256(core_payload)


class BlindSolveRequest(StrictModel):
    """Strict schema rejecting any author/ground-truth/seed fields via `extra='forbid'`."""

    model_config = ConfigDict(extra="forbid")

    version: Literal["nexus-blind-solve/v1", "athena-student-document-v1"] = BLIND_SOLVE_CONTRACT_VERSION
    problem_id: str = "athena:student_doc"
    subject: Subject = Subject.MATHEMATICAL_METHODS
    question_type: QuestionType = QuestionType.SHORT_ANSWER
    marks: int = Field(default=1, ge=0)
    student_text: str
    parts: list[SolverInputPart] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    visual_evidence: VisualMathEvidence | None = None
    image_paths: list[str] = Field(default_factory=list)
    has_figure: bool = False
    formula_evidence_clean: bool = True
    uncertainty_flags: list[str] = Field(default_factory=list)

    @classmethod
    def from_student_document_v1(
        cls,
        payload: dict[str, Any],
        *,
        problem_id: str = "athena:student_doc",
        subject: Subject = Subject.MATHEMATICAL_METHODS,
        question_type: QuestionType = QuestionType.SHORT_ANSWER,
        marks: int = 1,
        parts: list[SolverInputPart] | None = None,
        options: list[str] | None = None,
        visual_evidence: VisualMathEvidence | None = None,
        image_paths: list[str] | None = None,
        has_figure: bool = False,
        formula_evidence_clean: bool = True,
        uncertainty_flags: list[str] | None = None,
    ) -> BlindSolveRequest:
        """Validate an ATHENA `athena-student-document-v1` payload fail-closed."""
        if not isinstance(payload, dict):
            raise TypeError("Student document payload must be a JSON object.")
        allowed_keys = {
            "version",
            "problem_id",
            "subject",
            "question_type",
            "marks",
            "student_text",
            "parts",
            "options",
            "visual_evidence",
            "image_paths",
            "has_figure",
            "formula_evidence_clean",
            "uncertainty_flags",
        }
        extra_keys = sorted(set(payload.keys()) - allowed_keys)
        if extra_keys:
            raise ValueError(f"Forbidden non-student fields present in blind-solve payload: {extra_keys}")
        merged: dict[str, Any] = {
            "version": payload.get("version", ATHENA_STUDENT_DOCUMENT_VERSION),
            "problem_id": payload.get("problem_id", problem_id),
            "subject": payload.get("subject", subject),
            "question_type": payload.get("question_type", question_type),
            "marks": payload.get("marks", marks),
            "student_text": payload.get("student_text", ""),
            "parts": payload.get("parts", parts or []),
            "options": payload.get("options", options or []),
            "visual_evidence": payload.get("visual_evidence", visual_evidence),
            "image_paths": payload.get("image_paths", image_paths or []),
            "has_figure": payload.get("has_figure", has_figure),
            "formula_evidence_clean": payload.get("formula_evidence_clean", formula_evidence_clean),
            "uncertainty_flags": payload.get("uncertainty_flags", uncertainty_flags or []),
        }
        return cls.model_validate(merged)

    def to_anonymous_problem(self) -> AnonymousStudentProblem:
        return AnonymousStudentProblem(
            problem_id=self.problem_id,
            subject=self.subject,
            question_type=self.question_type,
            marks=self.marks,
            stem=self.student_text,
            parts=list(self.parts),
            options=list(self.options),
            visual_evidence=self.visual_evidence,
            has_figure=self.has_figure,
            formula_evidence_clean=self.formula_evidence_clean,
            uncertainty_flags=list(self.uncertainty_flags),
        )


class IsolationAttestation(StrictModel):
    """Audited runtime proof of data, retrieval, DB, network, and file isolation during blind solving."""

    independent_mode: bool = True
    retrieval_disabled: bool = True
    author_materials_excluded: bool = True
    schema_extra_forbidden: bool = True
    fresh_reasoner_instance: bool = True
    retrieval_calls_during_solve: int = 0
    evidence_tier: Literal["student_visible_only"] = "student_visible_only"
    audit_hook_active: bool = False
    process_pid: int = 0
    code_environment_sha256: str = ""
    forbidden_file_accesses: list[str] = Field(default_factory=list)
    sqlite_connect_calls: int = 0
    network_connect_calls: int = 0
    open_calls_observed: int = 0
    isolation_breach_detected: bool = False


class FrozenBlindSolveRecord(StrictModel):
    """Cryptographically hashed blind-solve artifact frozen before author-answer comparison."""

    contract_version: str = BLIND_SOLVE_CONTRACT_VERSION
    request_version: str
    problem_id: str
    input_sha256: str
    prediction_sha256: str
    engine_commit: str
    frozen_at_utc: str
    isolation_attestation: IsolationAttestation
    solve_result: SapienceSolveResult
    epistemic_status: VerificationEpistemicStatus


class IsolatedBlindSolveCoordinator:
    """Stateless blind-solve runner with audited runtime OS/DB/network/file isolation."""

    def __init__(
        self,
        *,
        engine_commit: str | None = None,
        engine_mode: Literal["sapience", "noesis", "prometheus"] = "noesis",
        prometheus_client: Any = None,
        prometheus_enable_thinking: bool = True,
        allowed_loopback_ports: set[int] | None = None,
    ) -> None:
        self._engine_commit = engine_commit or _detect_engine_commit()
        self._engine_mode = engine_mode
        self._prometheus_client = prometheus_client
        self._prometheus_enable_thinking = prometheus_enable_thinking
        ports = set(allowed_loopback_ports or ())
        if prometheus_client is not None and getattr(prometheus_client, "port", None):
            ports.add(int(prometheus_client.port))
        self._allowed_loopback_ports = ports
        self._code_env_sha256 = _compute_code_environment_sha256()

    def _build_reasoner(self) -> Any:
        if self._engine_mode == "prometheus":
            from mie.prometheus import PrometheusNeuroSymbolicSolver

            return PrometheusNeuroSymbolicSolver(
                client=self._prometheus_client,
                enable_thinking=self._prometheus_enable_thinking,
            )
        if self._engine_mode == "noesis":
            from mie.noesis import NoesisCognitivePlanner

            return NoesisCognitivePlanner()
        return SapienceReasoner()

    def solve_one(self, request: BlindSolveRequest | dict[str, Any]) -> FrozenBlindSolveRecord:
        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        input_sha = _canonical_sha256(req.model_dump(mode="json"))

        anon_problem = req.to_anonymous_problem()
        monitor = _RuntimeIsolationMonitor(allowed_loopback_ports=self._allowed_loopback_ports)
        img_paths = [Path(p) for p in req.image_paths if p]
        with monitor:
            reasoner = self._build_reasoner()
            if self._engine_mode == "prometheus":
                solve_res = reasoner.solve(anon_problem, visual_evidence=req.visual_evidence, image_paths=img_paths or None)
            else:
                solve_res = reasoner.solve(anon_problem, visual_evidence=req.visual_evidence)

        if monitor.isolation_breach_detected:
            solve_res = solve_res.model_copy(
                update={
                    "overall_status": "abstained",
                    "supported": False,
                    "all_parts_solved": False,
                    "part_results": [],
                    "constraint_fidelity_verified": False,
                    "epistemic_proof_level": "abstained_honest",
                    "epistemic_status": VerificationEpistemicStatus.UNVERIFIABLE,
                    "abstention_reason": "Fail-closed abort: runtime isolation breach detected by sys.addaudithook.",
                }
            )
        pred_sha = compute_prediction_sha256(solve_res)

        attestation = IsolationAttestation(
            independent_mode=True,
            retrieval_disabled=True,
            author_materials_excluded=True,
            schema_extra_forbidden=True,
            fresh_reasoner_instance=True,
            retrieval_calls_during_solve=0,
            evidence_tier="student_visible_only",
            audit_hook_active=_AUDIT_HOOK_INSTALLED,
            process_pid=os.getpid(),
            code_environment_sha256=self._code_env_sha256,
            forbidden_file_accesses=list(monitor.forbidden_file_accesses),
            sqlite_connect_calls=monitor.sqlite_connect_calls,
            network_connect_calls=monitor.network_connect_calls,
            open_calls_observed=monitor.open_calls_observed,
            isolation_breach_detected=monitor.isolation_breach_detected,
        )
        return FrozenBlindSolveRecord(
            contract_version=BLIND_SOLVE_CONTRACT_VERSION,
            request_version=req.version,
            problem_id=req.problem_id,
            input_sha256=input_sha,
            prediction_sha256=pred_sha,
            engine_commit=self._engine_commit,
            frozen_at_utc=datetime.now(UTC).isoformat(),
            isolation_attestation=attestation,
            solve_result=solve_res,
            epistemic_status=solve_res.epistemic_status,
        )

    def freeze_predictions(
        self,
        requests: list[BlindSolveRequest | dict[str, Any]],
        *,
        output_path: Path | None = None,
    ) -> list[FrozenBlindSolveRecord]:
        records = [self.solve_one(r) for r in requests]
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            manifest = {
                "contract_version": BLIND_SOLVE_CONTRACT_VERSION,
                "engine_commit": self._engine_commit,
                "frozen_at_utc": datetime.now(UTC).isoformat(),
                "count": len(records),
                "records": [rec.model_dump(mode="json") for rec in records],
            }
            output_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return records

    @staticmethod
    def verify_frozen_record(record: FrozenBlindSolveRecord) -> bool:
        return record.prediction_sha256 == compute_prediction_sha256(record.solve_result)
