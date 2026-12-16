"""Versioned, fail-closed Evidence-Driven Admission Policy decoupling confidence from verification."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from mie.data.schemas import (
    SEALED_SPLITS,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    QualityTier,
    SourceFidelityEvidence,
    StrictModel,
    UsagePermissionTier,
    VerificationEpistemicStatus,
    VerificationEvidenceBundle,
)

POLICY_VERSION = "admission-v1.0"
KNOWN_CONTRACTS = frozenset({"question-record/v1", "vce-question-bank", "legacy-bank/v2"})


def has_damaged_latex_syntax(text: str) -> str | None:
    """Detect broken LaTeX delimiters, unbalanced braces, or OCR replacement glyphs."""
    if not text:
        return None
    if "\ufffd" in text or "[OCR_ERROR]" in text:
        return "ocr_replacement_glyph"
    if text.count(r"\(") != text.count(r"\)"):
        return "unbalanced_inline_math_delimiters"
    if text.count(r"\[") != text.count(r"\]"):
        return "unbalanced_display_math_delimiters"
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return "unbalanced_closing_brace"
    if depth != 0:
        return "unclosed_curly_brace"
    if re.search(r"\\(?:frac|sqrt)\s*\{\s*\}", text):
        return "empty_frac_or_sqrt"
    return None


class AdmissionDecision(StrictModel):
    """Auditable outcome produced by EvidenceDrivenAdmissionPolicy."""

    policy_version: str = POLICY_VERSION
    contract_valid: bool
    quality_tier: QualityTier
    usage_tier: UsagePermissionTier
    retrievable: bool
    admitted_for_generation: bool
    quarantined: bool
    quarantine_reasons: list[str] = Field(default_factory=list)
    decision_rationale: str = ""


class EvidenceDrivenAdmissionPolicy:
    """Evaluates multi-dimensional verification evidence under fail-closed security rules."""

    def __init__(self, *, policy_version: str = POLICY_VERSION) -> None:
        self.policy_version = policy_version

    @staticmethod
    def validate_contract_header(
        contract_name: str,
        contract_minor: int | None = None,
    ) -> tuple[bool, str | None]:
        if contract_name not in KNOWN_CONTRACTS:
            return False, f"unknown_contract:{contract_name}"
        if contract_name == "question-record/v1" and contract_minor not in (None, 0, 1, 2):
            return False, f"unsupported_contract_minor:{contract_minor}"
        return True, None

    @staticmethod
    def build_evidence_bundle(
        *,
        extraction_confidence: float | None = None,
        warning_free: bool = False,
        latex_syntax_ok: bool = False,
        structure_valid: bool | None = None,
        source_fidelity: SourceFidelityEvidence | None = None,
        semantics_status: Literal["not_assessed", "verified", "failed"] = "not_assessed",
        answers_status: Literal["not_assessed", "verified", "failed"] = "not_assessed",
        teacher_review_status: Literal["not_assessed", "approved", "rejected"] = "not_assessed",
        uncertainty_flags: list[str] | None = None,
        titan_evidence_status: Literal["known_defect", "insufficient_evidence", "not_verified", "unprovided"] = "unprovided",
        titan_defects: list[str] | None = None,
        contract_version: str = "question-record/v1.1",
        kb_eligible_legacy_hint: bool | None = None,
    ) -> VerificationEvidenceBundle:
        return VerificationEvidenceBundle(
            extraction_confidence=extraction_confidence,
            warning_free=warning_free,
            latex_syntax_ok=latex_syntax_ok,
            structure_valid=structure_valid,
            source_fidelity=source_fidelity or SourceFidelityEvidence(),
            semantics_status=semantics_status,
            answers_status=answers_status,
            teacher_review_status=teacher_review_status,
            uncertainty_flags=list(uncertainty_flags or []),
            titan_evidence_status=titan_evidence_status,
            titan_defects=list(titan_defects or []),
            contract_version=contract_version,
            policy_version=POLICY_VERSION,
            kb_eligible_legacy_hint=kb_eligible_legacy_hint,
        )

    def evaluate(
        self,
        question: CanonicalQuestion,
        *,
        evidence: VerificationEvidenceBundle | None = None,
        upstream_admission_tier: str | None = None,
        contract_valid: bool = True,
        contract_error: str | None = None,
        allow_sealed: bool = False,
    ) -> AdmissionDecision:
        ev = evidence or question.verification_evidence

        if question.split_set in SEALED_SPLITS and not allow_sealed:
            raise DatasetLeakageError(
                f"Blocked sealed split record {question.source_id} ({question.split_set.value}) in admission policy"
            )

        if question.split_set in SEALED_SPLITS:
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=contract_valid,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.ARCHIVE_ONLY,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=["sealed_split_fail_closed"],
                decision_rationale="Sealed holdout/blind split records are never retrievable or RAG-admitted.",
            )

        reasons: list[str] = list(ev.uncertainty_flags)
        full_text = " ".join([question.stem, *(p.text for p in question.parts)]).strip()
        latex_err = has_damaged_latex_syntax(full_text)
        if latex_err:
            tag = f"damaged_latex:{latex_err}"
            if tag not in reasons:
                reasons.append(tag)

        # Structural & marks integrity checks (decoupled from confidence)
        marks_bad = (
            question.marks <= 0
            or question.marks_mismatch
            or (bool(question.parts) and sum(p.marks for p in question.parts) != question.marks)
        )
        if marks_bad and "marks_mismatch" not in reasons:
            reasons.append("marks_mismatch")
        if not question.answers and "missing_answers" not in reasons:
            reasons.append("missing_answers")

        # 1. Unknown or unsupported contract versions fail closed
        if not contract_valid:
            if contract_error and contract_error not in reasons:
                reasons.append(contract_error)
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=False,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.PENDING_HUMAN_REVIEW,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons or ["unknown_contract_version"],
                decision_rationale="Unknown or unsupported upstream contract version failed closed.",
            )

        # 2. Archive-only records: SACE, examiner reports, or empty body VCE items
        if (
            question.input_type != "vce"
            or not full_text
            or (upstream_admission_tier or "").strip().lower() == "archive"
        ):
            if question.input_type != "vce" and f"input:{question.input_type}" not in reasons:
                reasons.append(f"input:{question.input_type}")
            if not full_text and "empty_extracted_text" not in reasons:
                reasons.append("empty_extracted_text")
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.ARCHIVE_ONLY,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Non-VCE or empty-content archive record retained for lineage only; blocked from VCE search and RAG.",
            )

        # 3. Rejected / Failed source fidelity or failed semantic verification
        if ev.teacher_review_status == "rejected":
            if "teacher_rejected" not in reasons:
                reasons.append("teacher_rejected")
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.REJECTED,
                usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Explicit teacher rejection blocks retrieval and generation.",
            )

        invalid_evidence = {reason for fr in question.formula_records for reason in fr.unusable_evidence_reasons}
        if invalid_evidence or ev.source_fidelity.status == "failed" or ev.semantics_status == "failed":
            reasons.extend(sorted(invalid_evidence.difference(reasons)))
            if ev.source_fidelity.status == "failed" and "source_fidelity_failed" not in reasons:
                reasons.append("source_fidelity_failed")
            if ev.semantics_status == "failed" and "semantic_verification_failed" not in reasons:
                reasons.append("semantic_verification_failed")
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Failed source fidelity or mathematical semantics isolated to dev_diagnostic.",
            )

        # 3b. TITAN evidence contract `known_defect` & `insufficient_evidence` fail-closed isolation
        if ev.titan_evidence_status in ("known_defect", "insufficient_evidence"):
            tag_status = f"titan_evidence_{ev.titan_evidence_status}"
            if tag_status not in reasons:
                reasons.append(tag_status)
            for td in ev.titan_defects:
                tag = f"titan_defect:{td}"
                if tag not in reasons:
                    reasons.append(tag)
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC,
                retrievable=False,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale=(
                    f"Blocked from trusted retrieval and generation due to upstream titan-evidence/v1 {ev.titan_evidence_status}."
                ),
            )

        # 4. Strict fail-closed check on source_fidelity (high confidence or attached answers CANNOT promote without this!)
        sf_verified = (
            ev.source_fidelity.status == "verified"
            and bool(ev.source_fidelity.method)
            and bool(ev.source_fidelity.scope)
        )
        syntax_verified = ev.latex_syntax_ok and (latex_err is None)
        if not sf_verified:
            if "source_fidelity_not_verified" not in reasons:
                reasons.append("source_fidelity_not_verified")
            diag_flag = (
                (not syntax_verified)
                or (ev.structure_valid is False)
                or any(
                    f.startswith(("formula-unparsed", "ocr-text", "crop-flagged", "damaged_latex:", "text_layer_replacement_char"))
                    for f in reasons
                )
            )
            usage = UsagePermissionTier.DEV_DIAGNOSTIC if diag_flag else UsagePermissionTier.PENDING_HUMAN_REVIEW
            # Warning-free VCE DEV questions awaiting source fidelity stay searchable in CURATED_SEARCH (`retrievable=True`)
            # while damaged/unparsed items are quarantined to `DEV_DIAGNOSTIC` (`retrievable=False`, `admitted_for_generation=False`).
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=usage,
                retrievable=(not diag_flag),
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Quarantined below AUTO_VERIFIED: source_fidelity.status != 'verified' (decoupled from extraction_confidence).",
            )

        # 5. Source fidelity IS verified — require LaTeX syntax + MIE semantics before verified tiers
        if not syntax_verified or ev.structure_valid is False:
            if not syntax_verified and "latex_syntax_not_ok" not in reasons:
                reasons.append("latex_syntax_not_ok")
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC,
                retrievable=True,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Source fidelity verified, but syntax/structure check incomplete.",
            )

        if ev.semantics_status != "verified":
            if "semantics_not_verified" not in reasons:
                reasons.append("semantics_not_verified")
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.RAW_PARSED,
                usage_tier=UsagePermissionTier.PENDING_SEMANTIC_VERIFICATION,
                retrievable=True,
                admitted_for_generation=False,
                quarantined=True,
                quarantine_reasons=reasons,
                decision_rationale="Source fidelity verified; awaiting MIE CanonicalMathIR semantic verification.",
            )

        # 6. Both source_fidelity AND MIE semantics verified -> check answers, marks, split & teacher approval
        answers_verified = (
            ev.answers_status == "verified"
            and bool(question.answers)
            and question.verification_status != VerificationEpistemicStatus.PROVED_INCORRECT
        )
        is_dev_or_prod = question.split_set in (DatasetSplit.DEV, DatasetSplit.PRODUCTION)

        if ev.teacher_review_status == "approved" and answers_verified and not marks_bad:
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.TEACHER_APPROVED,
                usage_tier=UsagePermissionTier.TEACHER_APPROVED_CURATED,
                retrievable=True,
                admitted_for_generation=is_dev_or_prod,
                quarantined=not is_dev_or_prod,
                quarantine_reasons=[] if is_dev_or_prod else ["non_dev_split_rag_blocked"],
                decision_rationale="Teacher-approved with full source fidelity, MIE semantics, and verified answers.",
            )

        if answers_verified and not marks_bad:
            if is_dev_or_prod:
                return AdmissionDecision(
                    policy_version=self.policy_version,
                    contract_valid=True,
                    quality_tier=QualityTier.AUTO_VERIFIED,
                    usage_tier=UsagePermissionTier.HIGH_TRUST_GENERATION_REF,
                    retrievable=True,
                    admitted_for_generation=True,
                    quarantined=False,
                    quarantine_reasons=[],
                    decision_rationale="Admitted to high-trust DEV generation RAG after source fidelity, semantic, and answer verification.",
                )
            return AdmissionDecision(
                policy_version=self.policy_version,
                contract_valid=True,
                quality_tier=QualityTier.AUTO_VERIFIED,
                usage_tier=UsagePermissionTier.VERIFIED_ANSWERS,
                retrievable=True,
                admitted_for_generation=False,
                quarantined=False,
                quarantine_reasons=["validation_split_rag_blocked"],
                decision_rationale="Validation record verified for evaluation only; blocked from generation RAG.",
            )

        return AdmissionDecision(
            policy_version=self.policy_version,
            contract_valid=True,
            quality_tier=QualityTier.RAW_PARSED,
            usage_tier=UsagePermissionTier.VERIFIED_MATH_CONTENT,
            retrievable=True,
            admitted_for_generation=False,
            quarantined=True,
            quarantine_reasons=reasons,
            decision_rationale="Verified math content usable for restricted search/study, excluded from unverified answer/generation RAG.",
        )


def reevaluate_question_admission(
    question: CanonicalQuestion,
    *,
    policy: EvidenceDrivenAdmissionPolicy | None = None,
    contract_valid: bool = True,
    allow_sealed: bool = False,
) -> tuple[CanonicalQuestion, AdmissionDecision]:
    """Recompute usage permission, QualityTier, and RAG eligibility cleanly after updates/revocation."""
    pol = policy or EvidenceDrivenAdmissionPolicy()
    dec = pol.evaluate(
        question,
        evidence=question.verification_evidence,
        contract_valid=contract_valid,
        allow_sealed=allow_sealed,
    )
    updated = question.model_copy(
        update={
            "quality_tier": dec.quality_tier,
            "usage_tier": dec.usage_tier,
            "retrievable": dec.retrievable,
            "admitted_for_generation": dec.admitted_for_generation,
        }
    )
    return updated, dec
