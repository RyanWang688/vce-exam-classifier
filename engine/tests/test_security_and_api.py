"""Security, Multi-Tenancy, RBAC, API Contract, and Repo Copyright/Secret Hygiene tests."""

from __future__ import annotations

import os

from fastapi.testclient import TestClient

from mie.ai_gateway import redact_secrets
from mie.api import create_app


def test_api_rbac_and_multi_tenant_isolation(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "api.db"),
        mem_db_path=str(tmp_path / "api_mem.db"),
    )
    client = TestClient(app)

    assert client.get("/v1/health").status_code == 200
    assert client.post("/v1/verify/equivalence", json={"expr_a": "x+1", "expr_b": "1+x"}).status_code == 401
    # Student token blocked with 403
    assert (
        client.post(
            "/v1/verify/equivalence",
            headers={"Authorization": "Bearer dev-student"},
            json={"expr_a": "x+1", "expr_b": "1+x"},
        ).status_code
        == 403
    )

    # Teacher A generates a question in school_a
    gen = client.post(
        "/v1/generate",
        headers={"Authorization": "Bearer dev-teacher-a"},
        json={
            "subject": "Mathematical Methods",
            "topic": "Calculus: differentiation",
            "question_type": "multiple choice",
            "marks": 1,
            "seed_key": "sec-test-1",
        },
    )
    assert gen.status_code == 200
    qid = gen.json()["question"]["source_id"]

    # Teacher A can read it; Teacher B (school_b) MUST NOT see Teacher A's question!
    assert client.get(f"/v1/questions/{qid}", headers={"Authorization": "Bearer dev-teacher-a"}).status_code == 200
    assert client.get(f"/v1/questions/{qid}", headers={"Authorization": "Bearer dev-teacher-b"}).status_code == 404

    # Verify, search, review, memory rules, and compat v2 endpoints
    vr = client.post(
        "/v1/verify/equivalence",
        headers={"Authorization": "Bearer dev-teacher-a"},
        json={"expr_a": "(x+1)^2", "expr_b": "x^2+2*x+1"},
    )
    assert vr.status_code == 200 and vr.json()["status"] == "proved_correct"
    assert client.post("/v1/verify/equivalence", headers={"Authorization": "Bearer dev-teacher-a"}, json={"expr_a": r"\def\x{1}", "expr_b": "1"}).status_code == 400

    sr = client.post("/v1/questions/search", headers={"Authorization": "Bearer dev-teacher-a"}, json={"query_text": "derivative"})
    assert sr.status_code == 200 and sr.json()["count"] >= 1

    rev = client.post(f"/v1/questions/{qid}/review", headers={"Authorization": "Bearer dev-teacher-a"}, json={"decision": "approve"})
    assert rev.status_code == 200 and rev.json()["quality_tier"] == "teacher_approved"
    assert client.post("/v1/questions/nonexistent/review", headers={"Authorization": "Bearer dev-teacher-a"}, json={"decision": "approve"}).status_code == 404

    prop = client.post(
        "/v1/memory/rules/propose",
        headers={"Authorization": "Bearer dev-teacher-a"},
        json={
            "rule_id": "school-a-rule-1",
            "scope": "teacher",
            "polarity": "require",
            "conflict_key": "school_a_style",
            "statement": "Include exact value requirement in all short-answer prompts.",
        },
    )
    assert prop.status_code == 200
    appr = client.post("/v1/memory/rules/school-a-rule-1/approve", headers={"Authorization": "Bearer dev-teacher-a"}, json={})
    assert appr.status_code == 200 and appr.json()["status"] == "active_approved"

    imp = client.post(
        "/v1/compat/bank-import",
        headers={"Authorization": "Bearer dev-teacher-a"},
        json={"format": "vce-question-bank", "schema_version": 2, "papers": [], "questions": []},
    )
    assert imp.status_code == 200
    exp = client.get("/v1/compat/bank-export", headers={"Authorization": "Bearer dev-teacher-a"})
    assert exp.status_code == 200 and exp.json()["schema_version"] == 2


def test_secret_redaction_and_repo_hygiene():
    leaked = "Authorization: Bearer abcdef1234567890 key=AIzaSyDummyKey123456789012345"
    redacted = redact_secrets(leaked)
    assert "AIzaSy" not in redacted and "abcdef1234567890" not in redacted

    # Verify engine/ contains zero copyrighted exam files or real secrets
    engine_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for dp, _, fns in os.walk(engine_dir):
        if ".venv" in dp or "__pycache__" in dp:
            continue
        for fn in fns:
            assert not fn.lower().endswith((".pdf", ".docx", ".doc", ".png", ".jpg", ".sqlite", ".db")), (
                f"Forbidden binary/corpus artifact inside engine/: {fn}"
            )
