"""Enterprise 3-channel Hybrid Mathematical Retrieval Engine (FTS5 BM25 + MathAST + SVD Dense + RRF + MMR)."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np
from pydantic import Field
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

from mie.data.schemas import (
    SEALED_SPLITS,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    QualityTier,
    QuestionType,
    StrictModel,
    Subject,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.knowledge_graph import build_default_vcaa_knowledge_graph
from mie.retrieval.math_features import (
    QueryIntent,
    _semantic_verbal_tokens,
    build_fts_query,
    classify_query_intent,
    extract_concept_hierarchy,
    extract_core_terms,
    extract_math_structural_tokens,
    extract_math_task_facets,
    extract_operation_intents,
    extract_polarity_flags,
    question_search_document,
)
from mie.retrieval.reasoning_features import extract_reasoning_retrieval_features
from mie.retrieval.reranker import MathRelevanceReranker, RerankWeights

_DEFAULT_KG = build_default_vcaa_knowledge_graph()


class EmbeddingProviderPort(Protocol):
    """Port for pluggable dense text/math embeddings."""

    def fit_corpus(self, docs: list[str]) -> None: ...
    def encode_batch(self, docs: list[str]) -> np.ndarray: ...
    def encode_query(self, query: str) -> np.ndarray: ...


class LocalSVDEmbeddingProvider:
    """Fast, offline L2-normalized TF-IDF + TruncatedSVD dense embedder."""

    def __init__(self, dim: int = 96, max_vocab: int = 6000) -> None:
        self.dim = dim
        self.max_vocab = max_vocab
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.proj: np.ndarray | None = None  # shape: (vocab_size, k)

    @staticmethod
    def _tokens(text: str) -> list[str]:
        import re

        words = re.findall(r"[a-z0-9_]+", (text or "").lower())
        bigrams = [f"{words[i]}__{words[i + 1]}" for i in range(len(words) - 1)]
        return words + bigrams

    def fit_corpus(self, docs: list[str]) -> None:
        if not docs:
            self.vocab = {}
            self.proj = None
            return
        step = max(1, len(docs) // 5000)
        fit_docs = docs[::step][:5000]
        df: dict[str, int] = defaultdict(int)
        tokenized = [self._tokens(d) for d in fit_docs]
        for toks in tokenized:
            for t in set(toks):
                df[t] += 1
        top_terms = sorted(df.items(), key=lambda kv: (-kv[1], kv[0]))[: self.max_vocab]
        self.vocab = {t: i for i, (t, _) in enumerate(top_terms)}
        n_docs = len(fit_docs)
        v_size = len(self.vocab)
        if v_size == 0:
            self.proj = None
            return
        self.idf = np.array([math.log((n_docs + 1) / (df[t] + 1)) + 1.0 for t, _ in top_terms], dtype=np.float32)

        rows_idx, cols_idx, vals = [], [], []
        for r_i, toks in enumerate(tokenized):
            tf: dict[int, int] = defaultdict(int)
            for t in toks:
                if t in self.vocab:
                    tf[self.vocab[t]] += 1
            for c_i, cnt in tf.items():
                rows_idx.append(r_i)
                cols_idx.append(c_i)
                vals.append((1.0 + math.log(cnt)) * float(self.idf[c_i]))

        if not vals:
            self.proj = None
            return
        fit_mat = csr_matrix((vals, (rows_idx, cols_idx)), shape=(n_docs, v_size), dtype=np.float32)
        k = min(self.dim, min(fit_mat.shape) - 1)
        if k < 2:
            self.proj = np.eye(v_size, min(self.dim, v_size), dtype=np.float32)
            return
        _, _, vt = svds(fit_mat, k=k, random_state=42)
        self.proj = vt.T.astype(np.float32)

    def _tfidf_matrix(self, docs: list[str]) -> csr_matrix:
        v_size = len(self.vocab)
        rows_idx, cols_idx, vals = [], [], []
        assert self.idf is not None
        for r_i, doc in enumerate(docs):
            tf: dict[int, int] = defaultdict(int)
            for t in self._tokens(doc):
                if t in self.vocab:
                    tf[self.vocab[t]] += 1
            for c_i, cnt in tf.items():
                rows_idx.append(r_i)
                cols_idx.append(c_i)
                vals.append((1.0 + math.log(cnt)) * float(self.idf[c_i]))
        return csr_matrix((vals, (rows_idx, cols_idx)), shape=(len(docs), v_size), dtype=np.float32)

    def encode_batch(self, docs: list[str]) -> np.ndarray:
        if not docs or self.proj is None or not self.vocab:
            return np.zeros((len(docs), self.dim), dtype=np.float32)
        mat = self._tfidf_matrix(docs)
        dense = mat.dot(self.proj)
        norms = np.linalg.norm(dense, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (dense / norms).astype(np.float32)

    def encode_query(self, query: str) -> np.ndarray:
        return self.encode_batch([query])[0]


class RetrievalUsageContext(StrEnum):
    """Usage-aware retrieval consumer gate preventing cross-split, archive, or unverified RAG leakage."""

    CURATED_SEARCH = "curated_search"
    GENERATION_RAG = "generation_rag"
    VAL_EVALUATION = "val_evaluation"
    DEV_DIAGNOSTIC = "dev_diagnostic"


class RetrievalQuery(StrictModel):
    query_text: str = ""
    tenant_id: str = "shared_vcaa"
    subject: Subject | None = None
    topic: str | None = None
    question_type: QuestionType | None = None
    difficulty: str | None = None
    min_marks: int | None = None
    max_marks: int | None = None
    quality_tiers: list[QualityTier] | None = None
    splits: list[DatasetSplit] | None = None
    usage_context: RetrievalUsageContext = RetrievalUsageContext.CURATED_SEARCH
    include_dev_diagnostic: bool = False
    top_k: int = Field(default=10, ge=1, le=100)
    enable_bm25: bool = True
    enable_ast: bool = True
    enable_dense: bool = True
    enable_core_coverage: bool = True
    enable_kg_expansion: bool = True
    enable_adaptive_routing: bool = True
    diversity_lambda: float = Field(default=0.80, ge=0.0, le=1.0)
    enable_math_reranker: bool = True
    enable_mmr: bool = True
    enable_concept_bridge: bool = True
    enable_subexpr_skeleton: bool = True
    enable_operation_intent: bool = True
    enable_mri3_reasoning: bool = False
    rerank_pool: int = Field(default=120, ge=10, le=300)
    rerank_dense_weight: float = Field(default=0.45, ge=0.0, le=5.0)
    rerank_task_weight: float = Field(default=1.35, ge=0.0, le=5.0)
    rerank_conjunction_weight: float = Field(default=0.85, ge=0.0, le=5.0)
    rerank_ir_weight: float = Field(default=0.85, ge=0.0, le=5.0)
    rerank_concept_weight: float = Field(default=1.65, ge=0.0, le=5.0)
    rerank_intent_weight: float = Field(default=1.05, ge=0.0, le=5.0)
    rerank_subskel_weight: float = Field(default=0.85, ge=0.0, le=5.0)
    rerank_reasoning_weight: float = Field(default=1.25, ge=0.0, le=5.0)
    rerank_subpart_weight: float = Field(default=0.70, ge=0.0, le=5.0)


@dataclass(frozen=True)
class RetrievalHit:
    question: CanonicalQuestion
    score: float
    bm25_rank: int | None
    ast_rank: int | None
    dense_rank: int | None


class HybridMathRetrievalEngine:
    """Hybrid search combining FTS5 BM25, MathAST inverted index, and dense SVD embeddings."""

    def __init__(
        self,
        repo: SQLiteQuestionRepository,
        embedder: EmbeddingProviderPort | None = None,
    ) -> None:
        self.repo = repo
        self.embedder = embedder or LocalSVDEmbeddingProvider()
        self._sids: list[str] = []
        self._sid_to_idx: dict[str, int] = {}
        self._questions: dict[str, CanonicalQuestion] = {}
        self._ast_tags: dict[str, set[str]] = {}
        self._ast_inv: dict[str, list[str]] = defaultdict(list)
        self._subj_ast_inv: dict[tuple[str, str], list[str]] = defaultdict(list)
        self._core_terms: dict[str, frozenset[str]] = {}
        self._polarities: dict[str, frozenset[str]] = {}
        self._task_facets: dict[str, frozenset[str]] = {}
        self._stem_tags: dict[str, set[str]] = {}
        self._stem_tasks: dict[str, frozenset[str]] = {}
        self._has_stem: dict[str, bool] = {}
        self._reasoning_tags: dict[str, frozenset[str]] = {}
        self._part_reasoning_tags: dict[str, tuple[frozenset[str], ...]] = {}
        self._kg_strats: dict[str, frozenset[str]] = {}
        self._kg_inv: dict[str, list[str]] = defaultdict(list)
        self._occurrence_to_sid: dict[str, str] = {}
        self._dense_mat: np.ndarray | None = None
        self._subj_indices: dict[str, np.ndarray] = {}
        # (subject, topic, qtype, diff, marks, tier, tenant, split_set, input_type, retrievable, admitted_for_generation, usage_tier)
        self._meta: dict[str, tuple[str, str, str, str | None, int, str, str, str, str, bool, bool, str]] = {}
        self.indexed_splits: tuple[str, ...] = (DatasetSplit.DEV.value, DatasetSplit.PRODUCTION.value)
        self.last_build_ms: float = 0.0
        self.index_epoch: int = 0

    def rebuild_index(
        self,
        *,
        tenant_id: str = "shared_vcaa",
        allowed_splits: Sequence[DatasetSplit] = (DatasetSplit.DEV, DatasetSplit.PRODUCTION),
        batch_size: int = 5000,
    ) -> int:
        safe_splits = tuple(s for s in allowed_splits if s not in SEALED_SPLITS)
        if any(s in SEALED_SPLITS for s in allowed_splits):
            raise DatasetLeakageError("Sealed holdout/blind-test splits cannot be indexed")
        self.indexed_splits = tuple(s.value for s in safe_splits)
        t0 = time.perf_counter()
        self._sids.clear()
        self._sid_to_idx.clear()
        self._questions.clear()
        self._ast_tags.clear()
        self._ast_inv.clear()
        self._subj_ast_inv.clear()
        self._core_terms.clear()
        self._polarities.clear()
        self._task_facets.clear()
        self._stem_tags.clear()
        self._stem_tasks.clear()
        self._has_stem.clear()
        self._reasoning_tags.clear()
        self._part_reasoning_tags.clear()
        self._kg_strats.clear()
        self._kg_inv.clear()
        self._occurrence_to_sid.clear()
        self._subj_indices.clear()
        self._meta.clear()

        docs: list[str] = []
        subj_buckets: dict[str, list[int]] = defaultdict(list)
        for batch in self.repo.iter_indexable_questions(
            tenant_id=tenant_id,
            allowed_splits=safe_splits,
            batch_size=batch_size,
        ):
            for q in batch:
                idx = len(self._sids)
                self._sids.append(q.source_id)
                self._sid_to_idx[q.source_id] = idx
                self._questions[q.source_id] = q
                subj_buckets[q.subject.value].append(idx)
                doc = question_search_document(q)
                docs.append(doc)
                tags = extract_math_structural_tokens(doc, use_ir=True)
                for rec in q.formula_records[:10]:
                    if rec.occurrence_id:
                        self._occurrence_to_sid[rec.occurrence_id] = q.source_id
                    if rec.revoked or rec.evidence_stale:
                        continue
                    if rec.math_object_kind:
                        tags.add(f"ir_kind:{rec.math_object_kind}")
                    if rec.structural_hash:
                        tags.add(f"ir_hash:{rec.structural_hash[:12]}")
                rf_bundle = extract_reasoning_retrieval_features(doc, sub_parts=q.parts, ir_tags=tags)
                self._reasoning_tags[q.source_id] = rf_bundle.all_tags
                self._part_reasoning_tags[q.source_id] = rf_bundle.part_tags
                tags.update(
                    rf_bundle.gog_triples
                    | rf_bundle.reasoning_paths
                    | rf_bundle.deformations
                    | rf_bundle.domain_signatures
                )
                self._ast_tags[q.source_id] = tags
                for tg in tags:
                    self._ast_inv[tg].append(q.source_id)
                    self._subj_ast_inv[(q.subject.value, tg)].append(q.source_id)
                self._core_terms[q.source_id] = extract_core_terms(doc)
                self._polarities[q.source_id] = extract_polarity_flags(doc)
                self._task_facets[q.source_id] = extract_math_task_facets(doc)
                stem_only = (q.stem or "").strip()
                self._has_stem[q.source_id] = bool(stem_only)
                self._stem_tags[q.source_id] = extract_math_structural_tokens(stem_only, use_ir=True) if stem_only else set()
                self._stem_tasks[q.source_id] = extract_math_task_facets(stem_only) if stem_only else frozenset()
                matched_kg = frozenset(st.node_id for st, _ in _DEFAULT_KG.match_solution_strategies(doc, ir_tags=tags, subject=q.subject, top_k=2))
                self._kg_strats[q.source_id] = matched_kg
                for ks in matched_kg:
                    self._kg_inv[ks].append(q.source_id)
                self._meta[q.source_id] = (
                    q.subject.value,
                    q.topic,
                    q.question_type.value,
                    q.difficulty.value if q.difficulty else None,
                    q.marks,
                    q.quality_tier.value,
                    q.provenance.tenant_id,
                    q.split_set.value,
                    q.input_type,
                    q.retrievable,
                    q.admitted_for_generation,
                    q.usage_tier.value,
                )
        self._subj_indices = {k: np.asarray(v, dtype=np.int64) for k, v in subj_buckets.items()}

        if docs:
            self.embedder.fit_corpus(docs)
            self._dense_mat = self.embedder.encode_batch(docs)
        else:
            self._dense_mat = None
        self.last_build_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.index_epoch += 1
        return len(self._sids)

    def sync_question(self, q: CanonicalQuestion) -> None:
        """Synchronize updated question metadata/admission flags immediately without stale index leakage."""
        if q.split_set in SEALED_SPLITS or q.split_set.value not in self.indexed_splits:
            self._questions.pop(q.source_id, None)
            self._meta.pop(q.source_id, None)
            return
        self._questions[q.source_id] = q
        for rec in q.formula_records:
            if rec.occurrence_id:
                self._occurrence_to_sid[rec.occurrence_id] = q.source_id
        has_revoked_or_stale = any(r.revoked or r.evidence_stale for r in q.formula_records)
        eff_retrievable = q.retrievable and not has_revoked_or_stale
        eff_admitted = q.admitted_for_generation and not has_revoked_or_stale and not any(r.candidate_conflict for r in q.formula_records)
        self._meta[q.source_id] = (
            q.subject.value,
            q.topic,
            q.question_type.value,
            q.difficulty.value if q.difficulty else None,
            q.marks,
            q.quality_tier.value,
            q.provenance.tenant_id,
            q.split_set.value,
            q.input_type,
            eff_retrievable,
            eff_admitted,
            q.usage_tier.value,
        )
        self.index_epoch += 1

    def invalidate_questions(self, source_ids: Sequence[str]) -> int:
        """Immediately evict revoked, superseded, or stale questions from active retrieval serving."""
        evicted = 0
        for sid in source_ids:
            if sid in self._meta or sid in self._questions:
                self._meta.pop(sid, None)
                self._questions.pop(sid, None)
                evicted += 1
        if evicted:
            self.index_epoch += 1
        return evicted

    def invalidate_occurrence(self, occurrence_id: str) -> str | None:
        """Invalidate downstream question index entry associated with a revoked/superseded Contract v1.2 occurrence_id."""
        sid = self._occurrence_to_sid.get(occurrence_id)
        if sid is not None:
            self.invalidate_questions([sid])
        return sid

    def _matches_facets(self, sid: str, req: RetrievalQuery) -> bool:
        m = self._meta.get(sid)
        if m is None:
            return False
        subj, topic, qtype, diff, marks, tier, q_tenant, split_val, in_type, retrievable, admitted_gen, usage_tier = m
        if split_val in ("holdout_sealed", "blind_external_sealed"):
            return False
        if q_tenant not in ("shared_vcaa", req.tenant_id):
            return False
        if req.splits and split_val not in {s.value for s in req.splits}:
            return False
        if req.usage_context == RetrievalUsageContext.GENERATION_RAG:
            if (
                not admitted_gen
                or in_type != "vce"
                or split_val not in ("dev", "production")
                or tier not in ("gold_ground_truth", "teacher_approved", "auto_verified")
            ):
                return False
        elif req.usage_context == RetrievalUsageContext.CURATED_SEARCH:
            if (
                not retrievable
                or in_type != "vce"
                or tier == "rejected"
                or split_val not in ("dev", "production", "synthetic_benchmark")
                or usage_tier == "archive_only"
                or (usage_tier == "dev_diagnostic" and not req.include_dev_diagnostic)
            ):
                return False
        elif req.usage_context == RetrievalUsageContext.VAL_EVALUATION:
            if split_val != "val" or in_type != "vce":
                return False
        elif req.usage_context == RetrievalUsageContext.DEV_DIAGNOSTIC:
            if split_val != "dev" or tier == "rejected":
                return False
        if req.subject and subj != req.subject.value:
            return False
        if req.topic and topic != req.topic:
            return False
        if req.question_type and qtype != req.question_type.value:
            return False
        if req.difficulty and diff != req.difficulty:
            return False
        if req.min_marks is not None and marks < req.min_marks:
            return False
        if req.max_marks is not None and marks > req.max_marks:
            return False
        if req.quality_tiers and QualityTier(tier) not in req.quality_tiers:
            return False
        return True

    def _search_val_isolated(self, req: RetrievalQuery) -> list[RetrievalHit]:
        """Execute validation queries strictly against questions_fts_val without touching the DEV index."""
        if req.query_text.strip():
            fts_q = build_fts_query(req.query_text)
            rows = (
                self.repo.fts_search(
                    fts_q,
                    tenant_id=req.tenant_id,
                    subject=req.subject,
                    topic=req.topic,
                    allowed_splits=[DatasetSplit.VAL],
                    limit=req.top_k * 2,
                )
                if fts_q
                else []
            )
            hits: list[RetrievalHit] = []
            for idx, (_, sc, q) in enumerate(rows, 1):
                if q.split_set != DatasetSplit.VAL or q.input_type != "vce":
                    continue
                if req.question_type and q.question_type != req.question_type:
                    continue
                if req.difficulty and (q.difficulty.value if q.difficulty else None) != req.difficulty:
                    continue
                hits.append(RetrievalHit(question=q, score=round(sc, 6), bm25_rank=idx, ast_rank=None, dense_rank=None))
                if len(hits) >= req.top_k:
                    break
            return hits
        qs = self.repo.query_questions(
            tenant_id=req.tenant_id,
            subject=req.subject,
            topic=req.topic,
            question_type=req.question_type,
            difficulty=req.difficulty,
            splits=[DatasetSplit.VAL],
            vce_only=True,
            limit=req.top_k,
        )
        return [RetrievalHit(question=q, score=1.0, bm25_rank=None, ast_rank=None, dense_rank=None) for q in qs]

    def search(self, req: RetrievalQuery, *, stage1_pool_ids: list[str] | None = None) -> list[RetrievalHit]:
        """Optionally record the bounded fusion pool of this exact request before stage two."""
        if stage1_pool_ids is not None:
            stage1_pool_ids.clear()
        if req.splits and any(s in SEALED_SPLITS for s in req.splits):
            raise DatasetLeakageError("Sealed holdout/blind-test splits cannot be queried via HybridMathRetrievalEngine")
        if req.usage_context == RetrievalUsageContext.VAL_EVALUATION:
            return self._search_val_isolated(req)
        allowed_fts_splits = list(req.splits) if req.splits else [DatasetSplit(s) for s in self.indexed_splits if s != DatasetSplit.VAL.value]
        pool_k = max(req.rerank_pool if req.enable_math_reranker else 60, 100 if req.enable_math_reranker else 60, req.top_k * 6)
        intent = classify_query_intent(req.query_text) if req.enable_adaptive_routing else QueryIntent.FORMULA_STRUCTURAL
        q_core = extract_core_terms(req.query_text) if req.enable_core_coverage else frozenset()
        if not req.enable_concept_bridge and q_core:
            q_core = frozenset(t for t in q_core if not t.startswith("concept_"))
        q_pol = extract_polarity_flags(req.query_text) if req.enable_adaptive_routing else frozenset()
        q_tags = extract_math_structural_tokens(req.query_text, use_ir=True) if req.query_text.strip() else set()
        if not req.enable_concept_bridge:
            q_tags = {t for t in q_tags if not t.startswith("concept:")}
        if not req.enable_subexpr_skeleton:
            q_tags = {t for t in q_tags if not t.startswith("sub_skel:")}
        if not req.enable_operation_intent:
            q_tags = {t for t in q_tags if not t.startswith("op_intent:")}
        q_rf = (
            extract_reasoning_retrieval_features(req.query_text, ir_tags=q_tags)
            if (req.enable_mri3_reasoning and req.query_text.strip())
            else None
        )
        if q_rf is not None:
            q_tags.update(q_rf.gog_triples | q_rf.reasoning_paths | q_rf.deformations | q_rf.domain_signatures)

        q_dense_text = req.query_text
        if req.query_text.strip() and (req.enable_adaptive_routing or req.enable_math_reranker):
            sem_q = _semantic_verbal_tokens(
                extract_polarity_flags(req.query_text),
                extract_concept_hierarchy(req.query_text) if req.enable_concept_bridge else frozenset(),
                extract_operation_intents(req.query_text) if req.enable_operation_intent else frozenset(),
                broad=True,
            )
            if sem_q:
                q_dense_text = f"{req.query_text} {' '.join(sem_q)}"

        explicit_dense_only = req.enable_dense and not req.enable_bm25 and not req.enable_ast
        use_dense = req.enable_dense and (explicit_dense_only or bool(req.query_text.strip()))
        use_ast = req.enable_ast and (
            not req.enable_adaptive_routing
            or intent in (QueryIntent.FORMULA_STRUCTURAL, QueryIntent.MIXED_CONCEPT_FORMULA)
            or bool(q_tags)
        )

        # 1. BM25 via physically split-isolated SQLite FTS5
        bm25_ranks: dict[str, int] = {}
        if req.enable_bm25 and req.query_text.strip():
            fts_q = build_fts_query(
                req.query_text,
                include_semantic_bridges=(req.enable_adaptive_routing and req.enable_concept_bridge),
            )
            if fts_q:
                if self._sids:
                    id_hits = self.repo.fts_search_ids(
                        fts_q,
                        tenant_id=req.tenant_id,
                        subject=req.subject,
                        topic=req.topic,
                        allowed_splits=allowed_fts_splits,
                        limit=pool_k * 2,
                    )
                    rank = 1
                    for sid, _sc in id_hits:
                        if sid in self._questions and self._matches_facets(sid, req):
                            bm25_ranks[sid] = rank
                            rank += 1
                            if rank > pool_k:
                                break
                else:
                    hits = self.repo.fts_search(
                        fts_q,
                        tenant_id=req.tenant_id,
                        subject=req.subject,
                        topic=req.topic,
                        allowed_splits=allowed_fts_splits,
                        limit=pool_k * 2,
                    )
                    rank = 1
                    for sid, _sc, q in hits:
                        if sid not in self._meta:
                            self.sync_question(q)
                        if self._matches_facets(sid, req):
                            bm25_ranks[sid] = rank
                            rank += 1
                            if rank > pool_k:
                                break

        # 2. Typed-MathIR / SubExprAST / Concept-Intent structural channel
        ast_ranks: dict[str, int] = {}
        q_ast_motifs: set[str] = set()
        if use_ast and req.query_text.strip() and self._sids:
            q_ast_motifs = {
                tg
                for tg in q_tags
                if tg.startswith(("concept:", "op_intent:", "sub_skel:", "ast:", "ir:", "ir_kind:", "ir_type:", "ir_op:", "ir_dom:", "ir_ckind:", "ir_hash:", "gog:", "rpath:", "deform:", "domsig:"))
            }
            subj_filter = req.subject.value if req.subject else None
            def _postings(tg: str) -> list[str]:
                return self._subj_ast_inv.get((subj_filter, tg), []) if subj_filter is not None else self._ast_inv.get(tg, [])

            hi_tags = sorted((tg for tg in q_ast_motifs if _postings(tg)), key=lambda tg: len(_postings(tg)))
            sorted_tags = hi_tags[:16] if hi_tags else sorted(
                (tg for tg in q_tags if 0 < len(_postings(tg)) <= 2500),
                key=lambda tg: len(_postings(tg)),
            )[:8]
            if sorted_tags:
                overlap_w: dict[str, float] = defaultdict(float)
                overlap_cnt: dict[str, int] = defaultdict(int)
                for tg in sorted_tags:
                    postings = _postings(tg)
                    if tg.startswith("concept:"):
                        wt = 7.5
                    elif tg.startswith(("sub_skel:", "ir_hash:")):
                        wt = 6.5
                    elif tg.startswith("ir:"):
                        wt = 6.0
                    elif tg.startswith("op_intent:"):
                        wt = 5.0
                    elif tg.startswith(("ir_kind:", "ir_type:")):
                        wt = 4.5
                    elif tg.startswith("ast:"):
                        wt = 3.5
                    elif tg.startswith(("ir_op:", "ir_dom:", "ir_ckind:")):
                        wt = 2.2
                    else:
                        wt = 0.75
                    for sid in postings:
                        overlap_w[sid] += wt
                        overlap_cnt[sid] += 1
                top_overlap = sorted(overlap_w.items(), key=lambda kv: -kv[1])[: pool_k * 10]
                q_tag_len = len(sorted_tags)
                scored_ast: list[tuple[float, str]] = []
                for sid, w_score in top_overlap:
                    if not self._matches_facets(sid, req):
                        continue
                    inter = overlap_cnt[sid]
                    union_sz = q_tag_len + len(self._ast_tags[sid]) - inter
                    jac = (inter + 0.45 * w_score) / max(1, union_sz)
                    scored_ast.append((jac, sid))
                scored_ast.sort(key=lambda x: (-x[0], x[1]))
                for r, (_, sid) in enumerate(scored_ast[:pool_k], 1):
                    ast_ranks[sid] = r

        # 3. Knowledge Graph Strategy channel (bridging expressions & solution methods)
        kg_ranks: dict[str, int] = {}
        matched_q_kg: list[str] = []
        if req.enable_kg_expansion and req.query_text.strip() and self._sids:
            matched_q_kg = [
                st.node_id
                for st, _ in _DEFAULT_KG.match_solution_strategies(
                    req.query_text,
                    ir_tags=q_tags,
                    subject=req.subject,
                    top_k=2,
                )
            ]
            if matched_q_kg:
                kg_cands: list[str] = []
                for ks in matched_q_kg:
                    for sid in self._kg_inv.get(ks, ()):
                        if self._matches_facets(sid, req):
                            kg_cands.append(sid)
                            if len(kg_cands) >= pool_k * 2:
                                break
                for r, sid in enumerate(dict.fromkeys(kg_cands), 1):
                    kg_ranks[sid] = r

        # 4. Dense SVD semantic channel
        dense_ranks: dict[str, int] = {}
        if use_dense and req.query_text.strip() and self._dense_mat is not None and len(self._sids) > 0:
            qvec = self.embedder.encode_query(q_dense_text if not explicit_dense_only else req.query_text)
            if req.subject:
                sub_idx = self._subj_indices.get(req.subject.value)
                if sub_idx is not None and len(sub_idx) > 0:
                    sims = self._dense_mat[sub_idx] @ qvec
                    cand_n = min(len(sub_idx), pool_k * 5)
                    top_local = np.argpartition(-sims, cand_n - 1)[:cand_n]
                    top_local = top_local[np.argsort(-sims[top_local])]
                    top_indices = sub_idx[top_local]
                else:
                    top_indices = np.empty(0, dtype=np.int64)
            else:
                sims = self._dense_mat @ qvec
                cand_n = min(len(self._sids), pool_k * 5)
                top_indices = np.argpartition(-sims, cand_n - 1)[:cand_n]
                top_indices = top_indices[np.argsort(-sims[top_indices])]
            rank = 1
            for idx in top_indices:
                sid = self._sids[int(idx)]
                if not self._matches_facets(sid, req):
                    continue
                dense_ranks[sid] = rank
                rank += 1
                if rank > pool_k:
                    break

        # Fallback facet scan when query_text is empty
        all_cands = set(bm25_ranks) | set(ast_ranks) | set(kg_ranks) | set(dense_ranks)
        if not all_cands and not req.query_text.strip():
            rows = self.repo.query_questions(
                tenant_id=req.tenant_id,
                subject=req.subject,
                topic=req.topic,
                question_type=req.question_type,
                difficulty=req.difficulty,
                min_marks=req.min_marks,
                max_marks=req.max_marks,
                quality_tiers=req.quality_tiers,
                limit=req.top_k,
            )
            return [RetrievalHit(question=q, score=1.0, bm25_rank=None, ast_rank=None, dense_rank=None) for q in rows]

        # Reciprocal Rank Fusion + Core-Term Coverage + Intent-Aware Weights + Confounder Veto Reranker
        rrf_k = 60.0
        q_kg_set = set(matched_q_kg)
        if intent == QueryIntent.CONCEPT_METHOD:
            w_bm25, w_dense, w_ast, w_kg = (1.35, 1.35, 1.45, 0.90) if q_ast_motifs else (1.45, 1.55, 0.80, 0.85)
        elif intent == QueryIntent.MIXED_CONCEPT_FORMULA:
            w_bm25, w_dense, w_ast, w_kg = 1.30, 1.35, 1.60, 0.90
        else:
            w_bm25, w_dense, w_ast, w_kg = 1.20, 1.15, 1.75, 0.85

        fused: list[tuple[float, str]] = []
        for sid in all_cands:
            s = 0.0
            if sid in bm25_ranks:
                s += w_bm25 / (rrf_k + bm25_ranks[sid])
            if sid in ast_ranks:
                s += w_ast / (rrf_k + ast_ranks[sid])
            if sid in kg_ranks:
                s += w_kg / (rrf_k + kg_ranks[sid])
            if sid in dense_ranks:
                d_wt = 1.0 if explicit_dense_only else w_dense
                s += d_wt / (rrf_k + dense_ranks[sid])

            if req.enable_core_coverage and q_core and sid in self._core_terms:
                d_core = self._core_terms[sid]
                cov = len(q_core & d_core) / len(q_core)
                cand_tags_cov = self._ast_tags.get(sid, set())
                has_struct_match = bool(q_ast_motifs and (q_ast_motifs & cand_tags_cov))
                if cov == 0.0 and sid not in bm25_ranks:
                    if has_struct_match or (dense_ranks.get(sid, 999) <= 15 and ast_ranks.get(sid, 999) <= 15):
                        s *= 0.85
                    else:
                        s *= 0.25
                else:
                    s *= 1.0 + 1.85 * cov

            if req.enable_kg_expansion and q_kg_set and sid in self._kg_strats:
                if q_kg_set & self._kg_strats[sid]:
                    s *= 1.25

            if req.enable_adaptive_routing and q_pol:
                d_pol = self._polarities.get(sid, frozenset())
                veto = False
                if "exp_neg" in q_pol and "exp_pos_scaled" in d_pol:
                    veto = True
                elif "exp_pos_scaled" in q_pol and "exp_neg" in d_pol:
                    veto = True
                elif "cond_prob" in q_pol and "uncond_prob" in d_pol and "cond_prob" not in d_pol:
                    veto = True
                elif "ode_analytic" in q_pol and "ode_euler" in d_pol:
                    veto = True
                elif "consumer_gst" in q_pol and "consumer_gst" not in d_pol:
                    veto = True

                if veto:
                    s *= 0.08
                else:
                    pol_cov = len(q_pol & d_pol) / len(q_pol)
                    s *= 1.0 + 0.95 * pol_cov

            if q_ast_motifs:
                cand_tags = self._ast_tags.get(sid, set())
                inter_m = q_ast_motifs & cand_tags
                if inter_m:
                    m_frac = len(inter_m) / len(q_ast_motifs)
                    s *= 1.0 + 0.65 * m_frac
                else:
                    s *= 0.72

            q = self._questions[sid]
            if q.quality_tier in (QualityTier.GOLD_GROUND_TRUTH, QualityTier.TEACHER_APPROVED):
                s *= 1.08
            fused.append((s, sid))
        fused.sort(key=lambda x: (-x[0], x[1]))

        if stage1_pool_ids is not None:
            stage1_pool_ids.extend(sid for _, sid in fused[:req.rerank_pool])

        # Stage-2 interpretable mathematical relevance reranking over the bounded candidate pool
        if req.enable_math_reranker and req.query_text.strip() and fused:
            pool = fused[: req.rerank_pool]
            q_vec = self.embedder.encode_query(q_dense_text) if (req.enable_dense and self._dense_mat is not None and req.rerank_dense_weight > 0) else None
            dense_lookup = (
                {sid: self._dense_mat[self._sid_to_idx[sid]] for _, sid in pool if sid in self._sid_to_idx}
                if q_vec is not None and self._dense_mat is not None
                else None
            )
            reranker = MathRelevanceReranker(
                RerankWeights(
                    dense=req.rerank_dense_weight,
                    task=req.rerank_task_weight,
                    conjunction=req.rerank_conjunction_weight,
                    ir_constraint=req.rerank_ir_weight,
                    concept_hierarchy=req.rerank_concept_weight if req.enable_concept_bridge else 0.0,
                    operation_intent=req.rerank_intent_weight if req.enable_operation_intent else 0.0,
                    subexpr_skeleton=req.rerank_subskel_weight if req.enable_subexpr_skeleton else 0.0,
                    reasoning_graph=req.rerank_reasoning_weight if req.enable_mri3_reasoning else 0.0,
                    subpart_reasoning=req.rerank_subpart_weight if req.enable_mri3_reasoning else 0.0,
                )
            )
            breakdown = reranker.rerank(
                candidates=pool,
                q_tasks=extract_math_task_facets(req.query_text),
                q_core=q_core if q_core else extract_core_terms(req.query_text),
                q_tags=q_tags,
                q_pol=q_pol if q_pol else extract_polarity_flags(req.query_text),
                q_vec=q_vec,
                d_tasks=self._task_facets,
                d_core=self._core_terms,
                d_tags=self._ast_tags,
                d_pol=self._polarities,
                dense_lookup=dense_lookup,
                d_stem_tasks=self._stem_tasks,
                d_stem_tags=self._stem_tags,
                d_has_stem=self._has_stem,
                q_reasoning=(q_rf.all_tags if q_rf is not None else None),
                d_reasoning=(self._reasoning_tags if req.enable_mri3_reasoning else None),
                d_part_reasoning=(self._part_reasoning_tags if req.enable_mri3_reasoning else None),
            )
            fused = [(b.final_score, b.sid) for b in breakdown] + fused[req.rerank_pool :]

        if not req.enable_mmr:
            out_hits: list[RetrievalHit] = []
            seen_h: set[str] = set()
            for rel_score, sid in fused:
                q = self._questions[sid]
                if q.content_hash and q.content_hash in seen_h:
                    continue
                if q.content_hash:
                    seen_h.add(q.content_hash)
                out_hits.append(
                    RetrievalHit(
                        question=q,
                        score=round(rel_score, 6),
                        bm25_rank=bm25_ranks.get(sid),
                        ast_rank=ast_ranks.get(sid),
                        dense_rank=dense_ranks.get(sid),
                    )
                )
                if len(out_hits) >= req.top_k:
                    break
            return out_hits

        # MMR Diversity & near-duplicate suppression
        selected: list[RetrievalHit] = []
        seen_hashes: set[str] = set()
        seen_vecs: list[np.ndarray] = []
        lam = req.diversity_lambda

        candidates = fused[: max(req.top_k * 4, 40)]
        while candidates and len(selected) < req.top_k:
            best_idx = 0
            best_mmr = -1e9
            for i, (rel_score, sid) in enumerate(candidates):
                q = self._questions[sid]
                if q.content_hash and q.content_hash in seen_hashes:
                    continue
                redun = 0.0
                if self._dense_mat is not None and sid in self._sid_to_idx and seen_vecs:
                    v = self._dense_mat[self._sid_to_idx[sid]]
                    redun = max(float(np.dot(v, sv)) for sv in seen_vecs)
                mmr_score = lam * rel_score - (1.0 - lam) * redun * 0.01
                if mmr_score > best_mmr:
                    best_mmr = mmr_score
                    best_idx = i
            rel_score, sid = candidates.pop(best_idx)
            q = self._questions[sid]
            if q.content_hash and q.content_hash in seen_hashes:
                continue
            if q.content_hash:
                seen_hashes.add(q.content_hash)
            if self._dense_mat is not None and sid in self._sid_to_idx:
                seen_vecs.append(self._dense_mat[self._sid_to_idx[sid]])
            selected.append(
                RetrievalHit(
                    question=q,
                    score=round(rel_score, 6),
                    bm25_rank=bm25_ranks.get(sid),
                    ast_rank=ast_ranks.get(sid),
                    dense_rank=dense_ranks.get(sid),
                )
            )
        return selected
