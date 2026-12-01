"""Enterprise 3-channel Hybrid Mathematical Retrieval Engine (FTS5 BM25 + MathAST + SVD Dense + RRF + MMR)."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from pydantic import Field
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

from mie.data.schemas import (
    CanonicalQuestion,
    QualityTier,
    QuestionType,
    StrictModel,
    Subject,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.retrieval.math_features import (
    build_fts_query,
    extract_math_structural_tokens,
    question_search_document,
)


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

        words = re.findall(r"[a-z0-9]+", (text or "").lower())
        bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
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
        _, _, vt = svds(fit_mat, k=k)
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
    top_k: int = Field(default=10, ge=1, le=100)
    enable_bm25: bool = True
    enable_ast: bool = True
    enable_dense: bool = True
    diversity_lambda: float = Field(default=0.80, ge=0.0, le=1.0)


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
        self._dense_mat: np.ndarray | None = None
        self._subj_indices: dict[str, np.ndarray] = {}
        self._meta: dict[str, tuple[str, str, str, str | None, int, str, str]] = {}
        self.last_build_ms: float = 0.0

    def rebuild_index(self, *, tenant_id: str = "shared_vcaa", batch_size: int = 5000) -> int:
        t0 = time.perf_counter()
        self._sids.clear()
        self._sid_to_idx.clear()
        self._questions.clear()
        self._ast_tags.clear()
        self._ast_inv.clear()
        self._subj_indices.clear()
        self._meta.clear()

        docs: list[str] = []
        subj_buckets: dict[str, list[int]] = defaultdict(list)
        for batch in self.repo.iter_indexable_questions(tenant_id=tenant_id, batch_size=batch_size):
            for q in batch:
                idx = len(self._sids)
                self._sids.append(q.source_id)
                self._sid_to_idx[q.source_id] = idx
                self._questions[q.source_id] = q
                subj_buckets[q.subject.value].append(idx)
                doc = question_search_document(q)
                docs.append(doc)
                tags = extract_math_structural_tokens(doc)
                self._ast_tags[q.source_id] = tags
                for tg in tags:
                    self._ast_inv[tg].append(q.source_id)
                self._meta[q.source_id] = (
                    q.subject.value,
                    q.topic,
                    q.question_type.value,
                    q.difficulty.value if q.difficulty else None,
                    q.marks,
                    q.quality_tier.value,
                    q.provenance.tenant_id,
                )
        self._subj_indices = {k: np.asarray(v, dtype=np.int64) for k, v in subj_buckets.items()}

        if docs:
            self.embedder.fit_corpus(docs)
            self._dense_mat = self.embedder.encode_batch(docs)
        else:
            self._dense_mat = None
        self.last_build_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return len(self._sids)

    def _matches_facets(self, sid: str, req: RetrievalQuery) -> bool:
        m = self._meta.get(sid)
        if m is None:
            return False
        subj, topic, qtype, diff, marks, tier, q_tenant = m
        if q_tenant not in ("shared_vcaa", req.tenant_id):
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

    def search(self, req: RetrievalQuery) -> list[RetrievalHit]:
        pool_k = max(60, req.top_k * 6)

        # 1. BM25 via SQLite FTS5
        bm25_ranks: dict[str, int] = {}
        if req.enable_bm25 and req.query_text.strip():
            fts_q = build_fts_query(req.query_text)
            if fts_q:
                hits = self.repo.fts_search(
                    fts_q,
                    tenant_id=req.tenant_id,
                    subject=req.subject,
                    topic=req.topic,
                    limit=pool_k * 2,
                )
                rank = 1
                for sid, _sc, q in hits:
                    if sid not in self._questions:
                        self._questions[sid] = q
                    if self._matches_facets(sid, req) if sid in self._meta else True:
                        bm25_ranks[sid] = rank
                        rank += 1
                        if rank > pool_k:
                            break

        # 2. MathAST structural channel
        ast_ranks: dict[str, int] = {}
        q_ast_motifs: set[str] = set()
        if req.enable_ast and req.query_text.strip() and self._sids:
            q_tags = extract_math_structural_tokens(req.query_text)
            q_ast_motifs = {tg for tg in q_tags if tg.startswith("ast:")}
            if q_tags:
                # Prioritize high-signal ast:* motifs first, then rarest m3:* tokens
                sorted_tags = sorted(
                    (tg for tg in q_tags if tg in self._ast_inv),
                    key=lambda tg: (0 if tg.startswith("ast:") else 1, len(self._ast_inv[tg])),
                )[:14]
                overlap_w: dict[str, float] = defaultdict(float)
                overlap_cnt: dict[str, int] = defaultdict(int)
                max_posting = max(4000, min(20000, len(self._sids) // 2))
                subj_filter = req.subject.value if req.subject else None
                for tg in sorted_tags:
                    postings = self._ast_inv[tg]
                    if len(postings) > max_posting and len(sorted_tags) > 1:
                        continue
                    wt = 3.0 if tg.startswith("ast:") else 1.0
                    for sid in postings:
                        if subj_filter is not None and self._meta[sid][0] != subj_filter:
                            continue
                        overlap_w[sid] += wt
                        overlap_cnt[sid] += 1
                # Pre-sort by weighted overlap before full facet check + Jaccard scoring
                top_overlap = sorted(overlap_w.items(), key=lambda kv: -kv[1])[: pool_k * 16]
                q_tag_len = len(q_tags)
                scored_ast: list[tuple[float, str]] = []
                for sid, w_score in top_overlap:
                    if not self._matches_facets(sid, req):
                        continue
                    inter = overlap_cnt[sid]
                    union_sz = q_tag_len + len(self._ast_tags[sid]) - inter
                    jac = (inter + 0.35 * w_score) / max(1, union_sz)
                    scored_ast.append((jac, sid))
                scored_ast.sort(key=lambda x: (-x[0], x[1]))
                for r, (_, sid) in enumerate(scored_ast[:pool_k], 1):
                    ast_ranks[sid] = r

        # 3. Dense SVD semantic channel (subject-partitioned when subject facet is given)
        dense_ranks: dict[str, int] = {}
        if req.enable_dense and req.query_text.strip() and self._dense_mat is not None and len(self._sids) > 0:
            qvec = self.embedder.encode_query(req.query_text)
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
        all_cands = set(bm25_ranks) | set(ast_ranks) | set(dense_ranks)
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

        # Reciprocal Rank Fusion + Pedagogical Rerank
        rrf_k = 60.0
        fused: list[tuple[float, str]] = []
        for sid in all_cands:
            s = 0.0
            if sid in bm25_ranks:
                s += 1.65 / (rrf_k + bm25_ranks[sid])
            if sid in ast_ranks:
                s += 1.10 / (rrf_k + ast_ranks[sid])
            if sid in dense_ranks:
                s += 0.45 / (rrf_k + dense_ranks[sid])
            if sid in bm25_ranks and sid in ast_ranks:
                s *= 1.15
            q = self._questions[sid]
            if q_ast_motifs:
                cand_tags = self._ast_tags.get(sid, set())
                if q_ast_motifs.issubset(cand_tags):
                    s *= 1.35
                elif not (q_ast_motifs & cand_tags):
                    s *= 0.70
            if q.quality_tier in (QualityTier.GOLD_GROUND_TRUTH, QualityTier.TEACHER_APPROVED):
                s *= 1.08
            fused.append((s, sid))
        fused.sort(key=lambda x: (-x[0], x[1]))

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
