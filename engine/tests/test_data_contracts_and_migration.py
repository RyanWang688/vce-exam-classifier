"""Unit, Contract, Dedupe, Split-Isolation, and Migration Rollback tests for Module A."""

from __future__ import annotations

import os

import pytest

from mie.data import (
    AnswerSpec,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    Difficulty,
    FigureCurve,
    FigurePoint,
    FigureSpec,
    MigrationError,
    MigrationRunner,
    OriginType,
    Provenance,
    QualityTier,
    QuestionDeduplicator,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    SubPart,
    Unit,
    VceBankAdapter,
    VerificationEpistemicStatus,
    is_valid_topic,
    normalize_subject,
    syllabus_violations,
)
from mie.data.migration import SchemaMigration


def _sample_q(sid: str = "q1", **overrides) -> CanonicalQuestion:
    base = dict(
        source_id=sid,
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        difficulty=Difficulty.MEDIUM,
        stem="Find the derivative of \\(f(x) = x^3 - 3x\\).",
        parts=[SubPart(label="a", text="Find f'(x).", marks=3)],
        answers=[AnswerSpec(label="a", value_latex="3x^2 - 3")],
        split_set=DatasetSplit.DEV,
        quality_tier=QualityTier.AUTO_VERIFIED,
        verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, created_by="teacher_1", tenant_id="school_a"),
    )
    base.update(overrides)
    return CanonicalQuestion(**base)


def test_canonical_question_invariants():
    # Sub-part marks mismatch rejected on verified items
    with pytest.raises(ValueError, match="Sub-part marks sum"):
        _sample_q(marks=5)

    # Invalid MC answer letter rejected
    with pytest.raises(ValueError, match="out of range"):
        _sample_q(
            question_type=QuestionType.MULTIPLE_CHOICE,
            marks=1,
            options=["1", "2", "3", "4"],
            parts=[],
            answers=[AnswerSpec(label="MC", value_latex="E")],
        )

    # Unreviewed AI question cannot be teacher_approved
    with pytest.raises(ValueError, match="without reviewed_by"):
        _sample_q(
            quality_tier=QualityTier.TEACHER_APPROVED,
            provenance=Provenance(origin_type=OriginType.AI_GENERATED, created_by="bot", reviewed_by=None),
        )


def test_figure_spec_bounds():
    with pytest.raises(ValueError):
        FigureSpec(x_min=5, x_max=1, y_min=0, y_max=5)
    fig = FigureSpec(
        x_min=-2,
        x_max=4,
        y_min=-5,
        y_max=5,
        functions=[FigureCurve(expr="x^2", **{"from": -2, "to": 4})],
        points=[FigurePoint(x=0, y=0, label="(0, 0)")],
    )
    assert fig.functions[0].from_x == -2


def test_taxonomy_and_syllabus_guards():
    assert normalize_subject("VCE Mathematical Methods") == Subject.MATHEMATICAL_METHODS
    assert normalize_subject("Further Mathematics") == Subject.FURTHER_MATHEMATICS
    assert normalize_subject("Foundation Mathematics") == Subject.FOUNDATION_MATHEMATICS
    assert normalize_subject("Chemistry") == Subject.CHEMISTRY
    assert normalize_subject("Physics") == Subject.PHYSICS
    assert normalize_subject("Biology") == Subject.BIOLOGY
    assert normalize_subject("History") == Subject.OTHER
    assert is_valid_topic(Subject.MATHEMATICAL_METHODS, Unit.UNIT_3_4, "Calculus: differentiation")
    assert is_valid_topic(Subject.CHEMISTRY, Unit.UNIT_3_4, "Fuels")
    assert not is_valid_topic(Subject.GENERAL_MATHEMATICS, Unit.UNIT_3_4, "Complex numbers")
    assert syllabus_violations(Subject.MATHEMATICAL_METHODS, "Plot z on the Argand diagram")
    assert syllabus_violations(Subject.GENERAL_MATHEMATICS, r"Compute \int x^2 dx")


def test_v1_v2_to_v3_roundtrip_compatibility():
    legacy_v2 = {
        "format": "vce-question-bank",
        "schema_version": 2,
        "papers": [
            {
                "paper_id": "sha-abc",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "year": 2024,
                "publisher": "VCAA",
                "paper_title": "2024 MM Exam 1",
                "paper_type": "Exam 1",
                "question_ids": ["vcaa-2024-mm1-q1"],
                "source_assets": ["sha-abc#source-0"],
                "attachments": [{"kind": "solutions", "asset": "sha-abc#sol", "file_name": "sol.pdf"}],
            }
        ],
        "questions": [
            {
                "source_id": "vcaa-2024-mm1-q1",
                "paper_id": "sha-abc",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 3,
                "text": "Differentiate x^3.",
                "sub_parts": [{"label": "a", "text": "Part a", "marks": 3}],
                "confirmed": True,
                "source": {"label": "2024 VCAA MM1 Q1", "publisher": "VCAA", "year": 2024, "file_sha256": "sha-abc"},
            },
            {
                "source_id": "ai-gen-1",
                "generated": True,
                "status": "approved",
                "subject": "Mathematical Methods",
                "topic": "Calculus: differentiation",
                "question_type": "multiple choice",
                "marks": 1,
                "stem": "Let f(x)=x^2. Find f'(1).",
                "options": ["1", "2", "3", "4"],
                "answers": [{"label": "MC", "value": "B"}],
                "solution": "2x at 1 is 2.",
                "marking": "1 mark",
                "check_ok": True,
                "created": "2026-11-30T00:00:00Z",
                "source": {"label": "AI Gen"},
            },
        ],
    }
    papers, qs = VceBankAdapter.import_payload(legacy_v2)
    assert len(papers) == 1
    assert len(qs) == 2
    assert qs[1].verification_status == VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED

    exported = VceBankAdapter.export_payload(papers, qs)
    assert exported["schema_version"] == 2
    assert exported["format"] == "vce-question-bank"
    assert len(exported["papers"]) == 1
    assert len(exported["questions"]) == 2
    assert exported["questions"][1]["generated"] is True
    assert exported["questions"][1]["status"] == "approved"


def test_sqlite_split_isolation_and_audit_chain(tmp_path):
    db_path = str(tmp_path / "core.db")
    repo = SQLiteQuestionRepository(db_path)
    p = CanonicalPaper(paper_id="p1", subject=Subject.MATHEMATICAL_METHODS, split_set=DatasetSplit.HOLDOUT_SEALED)
    q_dev = _sample_q("q-dev", split_set=DatasetSplit.DEV)
    q_holdout = _sample_q("q-hold", split_set=DatasetSplit.HOLDOUT_SEALED)
    repo.upsert_papers([p])
    repo.upsert_questions([q_dev, q_holdout])

    assert repo.count_questions(tenant_id="school_a", include_sealed=False) == 1
    assert repo.count_questions(tenant_id="school_a", include_sealed=True) == 2

    with pytest.raises(DatasetLeakageError):
        repo.get_question("q-hold", tenant_id="school_a", allow_sealed=False)
    with pytest.raises(DatasetLeakageError):
        repo.query_questions(tenant_id="school_a", splits=[DatasetSplit.BLIND_EXTERNAL_SEALED], allow_sealed=False)

    # Sealed eval explicitly permitted
    assert repo.get_question("q-hold", tenant_id="school_a", allow_sealed=True) is not None

    # Tamper-evident audit log
    repo.append_audit_log(actor_id="teacher_1", tenant_id="school_a", action="create", resource_id="q-dev")
    repo.append_audit_log(actor_id="teacher_1", tenant_id="school_a", action="verify", resource_id="q-dev")
    ok, count = repo.verify_audit_chain()
    assert ok and count == 2

    # Corrupt audit_log row directly and verify tamper detection catches it
    with repo._connect() as conn:
        conn.execute("UPDATE audit_log SET action='tampered' WHERE seq=1")
        conn.commit()
    ok_after, bad_seq = repo.verify_audit_chain()
    assert ok_after is False and bad_seq == 1

    # Query with all facet filters + v1 list upgrade
    filtered = repo.query_questions(
        tenant_id="school_a",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        difficulty="medium",
        min_marks=1,
        max_marks=5,
        quality_tiers=[QualityTier.AUTO_VERIFIED],
    )
    assert len(filtered) == 1
    v1_papers, v1_qs = VceBankAdapter.import_payload(
        [
            {
                "source_id": "v1-q1",
                "subject": "General Mathematics",
                "topic": "Transition matrices",
                "question_type": "extended response",
                "marks": 4,
                "text": "Old v1 stem",
                "gen_parts": [{"label": "a", "text": "p", "marks": 4}],
                "difficulty": "hard",
                "snapshot": "data:image/png;base64,AAA",
                "source": {"label": "V1", "year": 2018},
            }
        ]
    )
    assert v1_papers == [] and len(v1_qs) == 1 and v1_qs[0].snapshot_asset == "v1-q1#snapshot"
    # Test Unit 1/2 normalization and invalid year/date resilience
    _, edge_qs = VceBankAdapter.import_payload(
        [
            {
                "source_id": "edge-1",
                "subject": "Mathematical Methods",
                "unit": "Unit 1/2",
                "topic": "Calculus",
                "question_type": "short answer",
                "marks": 2,
                "text": "Find f'(x).",
                "created": "not-a-date",
                "source": {"label": "Edge", "year": "9999"},
            }
        ]
    )
    assert edge_qs[0].unit == Unit.UNIT_1_2 and edge_qs[0].provenance.year is None

    # Migration checksum mismatch & empty upsert coverage
    assert repo.upsert_papers([]) == 0
    assert repo.upsert_questions([]) == 0
    m1_tampered = SchemaMigration(version=1, name="init", up_sql="CREATE TABLE items2 (id INT);", down_sql="")
    with pytest.raises(MigrationError, match="Checksum mismatch"):
        MigrationRunner(db_path, [m1_tampered]).apply_all()

    # Migration edge cases: dict options, invalid figure fallback, missing source_id skip
    _, misc_qs = VceBankAdapter.import_payload(
        {
            "papers": [{"paper_id": "", "subject": "Other"}, {"paper_id": "p-ok", "subject": "Physics", "year": "bad"}],
            "questions": [
                {"source_id": ""},
                {
                    "source_id": "misc-1",
                    "generated": True,
                    "status": "rejected",
                    "check_ok": False,
                    "subject": "Mathematical Methods",
                    "topic": "Calculus: differentiation",
                    "question_type": "multiple choice",
                    "marks": 1,
                    "options": [{"text": "A"}, {"text": "B"}, {"text": "C"}, {"text": "D"}],
                    "figure": {"x_min": 5, "x_max": 1},
                    "source": {"label": "Misc"},
                },
            ],
        }
    )
    assert len(misc_qs) == 1 and misc_qs[0].quality_tier == QualityTier.REJECTED and misc_qs[0].figure is None


def test_deduplicator_catches_exact_and_parameter_clone():
    q1 = _sample_q("orig", stem="Let f(x) = 2x^3 - 5x + 1. Find the gradient of the tangent at x = 2.")
    q_clone = _sample_q("clone", stem="Let g(t) = 4t^3 - 7t + 9. Find the gradient of the tangent at t = 3.")
    ded = QuestionDeduplicator()
    ded.index([q1])
    assert ded.check(q1.model_copy(update={"source_id": "dup_same"})) is not None
    m = ded.check(q_clone)
    assert m is not None and m.reason == "template_clone_skeleton"


def test_migration_runner_backup_and_rollback(tmp_path):
    db_path = str(tmp_path / "mig.db")
    bak_dir = str(tmp_path / "baks")
    m1 = SchemaMigration(version=1, name="init", up_sql="CREATE TABLE items (id INT PRIMARY KEY);", down_sql="DROP TABLE items;")
    m2_bad = SchemaMigration(version=2, name="broken", up_sql="CREATE TABLE broken_syntax (;", down_sql="")
    runner1 = MigrationRunner(db_path, [m1])
    assert runner1.apply_all(backup_dir=bak_dir) == [1]
    assert runner1.current_version() == 1

    runner2 = MigrationRunner(db_path, [m1, m2_bad])
    with pytest.raises(MigrationError, match="rolled back"):
        runner2.apply_all(backup_dir=bak_dir)
    assert runner2.current_version() == 1
    assert os.path.exists(os.path.join(bak_dir, "mig.db.bak"))
    assert runner1.rollback_to(0) == [1]
    assert runner1.current_version() == 0
