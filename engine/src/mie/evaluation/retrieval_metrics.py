"""Frozen Retrieval Evaluation Metric Protocol (`nexus-metrics-v1.0`, Operation NEXUS P0).

Reconciles historically reported Phase IV-C/IV-D metrics with Phase V-A/V-B metrics under exact,
unambiguous mathematical definitions:

1. `standard_recall_at_k`: |TopK ∩ R| / |R|
2. `capped_recall_at_k`: |TopK ∩ R| / min(k, |R|)  (historical IV-C/IV-D '@10')
3. `theoretical_standard_recall_ceiling_at_k`: min(k, |R|) / |R|  (0.6071 macro-avg on Frozen 64-query set)
4. `candidate_pool_standard_recall`: |Pool_M ∩ R| / |R|  (IV-D 82.48% at M=60; V-A 96.50% at M=120)
5. `oracle_topk_recall_within_pool`: min(k, |distinct_hashes(Pool_M ∩ R)|) / |R|
   (IV-D 59.99% at M=60 — maximum achievable Standard Recall@k given Pool_M & hash deduplication)
6. `fraction_of_theoretical_ceiling`: mean(standard_recall_at_k) / mean(theoretical_ceiling_at_k)
   (normalized achievement ratio against the hard Top-K bound; NOT a ceiling itself)
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from mie.data.schemas import StrictModel

FROZEN_METRIC_PROTOCOL_VERSION = "nexus-metrics-v1.0"


class RetrievalMetricReport(StrictModel):
    protocol_version: str = FROZEN_METRIC_PROTOCOL_VERSION
    queries_evaluated: int
    top_k: int
    standard_recall_at_k: float
    capped_recall_at_k: float
    candidate_pool_standard_recall: float
    oracle_topk_recall_within_pool: float
    theoretical_standard_recall_ceiling: float
    fraction_of_theoretical_ceiling: float
    loss_from_pool: float
    loss_from_ranking: float
    ndcg_at_k: float
    mrr_at_k: float


def standard_recall_at_k(ranked_ids: Sequence[str], relevant_ids: set[str] | frozenset[str], k: int) -> float:
    """Ordinary IR Recall@k = |TopK ∩ R| / |R|."""
    if not relevant_ids or k <= 0:
        return 0.0
    hits = sum(1 for doc_id in ranked_ids[:k] if doc_id in relevant_ids)
    return hits / len(relevant_ids)


def capped_recall_at_k(ranked_ids: Sequence[str], relevant_ids: set[str] | frozenset[str], k: int) -> float:
    """Capped Recall@k = |TopK ∩ R| / min(k, |R|) (matches historical IV-C/IV-D '@10')."""
    if not relevant_ids or k <= 0:
        return 0.0
    denom = min(k, len(relevant_ids))
    hits = sum(1 for doc_id in ranked_ids[:k] if doc_id in relevant_ids)
    return hits / max(1, denom)


def theoretical_standard_recall_ceiling_at_k(relevant_ids: set[str] | frozenset[str], k: int) -> float:
    """Exact oracle mathematical upper bound min(k, |R|) / |R| on Standard Recall@k."""
    if not relevant_ids or k <= 0:
        return 0.0
    return min(k, len(relevant_ids)) / len(relevant_ids)


def candidate_pool_standard_recall(pool_ids: Sequence[str], relevant_ids: set[str] | frozenset[str]) -> float:
    """Fraction of all relevant documents captured inside Stage-1 candidate pool: |Pool_M ∩ R| / |R|."""
    if not relevant_ids:
        return 0.0
    pool_hits = set(pool_ids) & relevant_ids
    return len(pool_hits) / len(relevant_ids)


def oracle_topk_recall_within_pool(
    pool_ids: Sequence[str],
    relevant_ids: set[str] | frozenset[str],
    content_hash_by_id: Mapping[str, str],
    k: int,
) -> float:
    """Oracle Standard Recall@k achievable within Pool_M respecting distinct content hashes: min(k, |hashes(Pool∩R)|) / |R|."""
    if not relevant_ids or k <= 0:
        return 0.0
    distinct_rel_hashes = {content_hash_by_id.get(sid, sid) for sid in pool_ids if sid in relevant_ids}
    return min(k, len(distinct_rel_hashes)) / len(relevant_ids)


def ndcg_at_k(ranked_ids: Sequence[str], relevant_ids: set[str] | frozenset[str], k: int) -> float:
    """Binary-relevance normalized discounted cumulative gain @ k."""
    if not relevant_ids or k <= 0:
        return 0.0
    dcg = sum(
        1.0 / math.log2(rank + 2)
        for rank, sid in enumerate(ranked_ids[:k])
        if sid in relevant_ids
    )
    ideal_hits = min(k, len(relevant_ids))
    idcg = sum(1.0 / math.log2(rank + 2) for rank in range(ideal_hits))
    return dcg / idcg if idcg > 0 else 0.0


def mrr_at_k(ranked_ids: Sequence[str], relevant_ids: set[str] | frozenset[str], k: int | None = None) -> float:
    """Reciprocal rank of the first relevant result within ranked_ids[:k]."""
    if not relevant_ids:
        return 0.0
    window = ranked_ids if k is None else ranked_ids[:k]
    for rank, sid in enumerate(window):
        if sid in relevant_ids:
            return 1.0 / (rank + 1)
    return 0.0


def fraction_of_theoretical_ceiling(macro_std_recall: float, macro_ceiling: float) -> float:
    """Normalized ratio macro_std_recall / macro_ceiling (achievement relative to the Top-K cap)."""
    if macro_ceiling <= 0.0:
        return 0.0
    return macro_std_recall / macro_ceiling


def aggregate_retrieval_metrics(
    per_query_records: Sequence[tuple[Sequence[str], Sequence[str], set[str] | frozenset[str]]],
    *,
    content_hash_by_id: Mapping[str, str] | None = None,
    k: int = 10,
) -> RetrievalMetricReport:
    """Aggregate all canonical retrieval metrics across evaluated queries."""
    hashes = content_hash_by_id or {}
    std_vals: list[float] = []
    cap_vals: list[float] = []
    pool_vals: list[float] = []
    ora_vals: list[float] = []
    ceil_vals: list[float] = []
    ndcg_vals: list[float] = []
    mrr_vals: list[float] = []

    for top_ids, pool_ids, rel_ids in per_query_records:
        if not rel_ids:
            continue
        std_vals.append(standard_recall_at_k(top_ids, rel_ids, k))
        cap_vals.append(capped_recall_at_k(top_ids, rel_ids, k))
        pool_vals.append(candidate_pool_standard_recall(pool_ids, rel_ids))
        ora_vals.append(oracle_topk_recall_within_pool(pool_ids, rel_ids, hashes, k))
        ceil_vals.append(theoretical_standard_recall_ceiling_at_k(rel_ids, k))
        ndcg_vals.append(ndcg_at_k(top_ids, rel_ids, k))
        mrr_vals.append(mrr_at_k(top_ids, rel_ids))

    n = len(std_vals)
    if n == 0:
        return RetrievalMetricReport(
            queries_evaluated=0,
            top_k=k,
            standard_recall_at_k=0.0,
            capped_recall_at_k=0.0,
            candidate_pool_standard_recall=0.0,
            oracle_topk_recall_within_pool=0.0,
            theoretical_standard_recall_ceiling=0.0,
            fraction_of_theoretical_ceiling=0.0,
            loss_from_pool=0.0,
            loss_from_ranking=0.0,
            ndcg_at_k=0.0,
            mrr_at_k=0.0,
        )

    m_std = sum(std_vals) / n
    m_cap = sum(cap_vals) / n
    m_pool = sum(pool_vals) / n
    m_ora = sum(ora_vals) / n
    m_ceil = sum(ceil_vals) / n
    return RetrievalMetricReport(
        queries_evaluated=n,
        top_k=k,
        standard_recall_at_k=round(m_std, 4),
        capped_recall_at_k=round(m_cap, 4),
        candidate_pool_standard_recall=round(m_pool, 4),
        oracle_topk_recall_within_pool=round(m_ora, 4),
        theoretical_standard_recall_ceiling=round(m_ceil, 4),
        fraction_of_theoretical_ceiling=round(fraction_of_theoretical_ceiling(m_std, m_ceil), 4),
        loss_from_pool=round(max(0.0, m_ceil - m_ora), 4),
        loss_from_ranking=round(max(0.0, m_ora - m_std), 4),
        ndcg_at_k=round(sum(ndcg_vals) / n, 4),
        mrr_at_k=round(sum(mrr_vals) / n, 4),
    )
