"""Module D: Enterprise Hybrid Mathematical Retrieval Engine."""

from mie.retrieval.engine import (
    EmbeddingProviderPort,
    HybridMathRetrievalEngine,
    LocalSVDEmbeddingProvider,
    RetrievalHit,
    RetrievalQuery,
    RetrievalUsageContext,
)
from mie.retrieval.math_features import (
    VCE_MATH_SYNONYMS,
    QueryIntent,
    build_fts_query,
    classify_query_intent,
    extract_core_terms,
    extract_math_structural_tokens,
    extract_math_task_facets,
    extract_polarity_flags,
    extract_typed_math_ir_tokens,
    question_search_document,
)
from mie.retrieval.reasoning_features import ReasoningFeatureBundle, extract_reasoning_retrieval_features
from mie.retrieval.reranker import MathRelevanceReranker, RerankBreakdown, RerankWeights

__all__ = [
    "EmbeddingProviderPort",
    "HybridMathRetrievalEngine",
    "LocalSVDEmbeddingProvider",
    "MathRelevanceReranker",
    "QueryIntent",
    "ReasoningFeatureBundle",
    "RerankBreakdown",
    "RerankWeights",
    "RetrievalHit",
    "RetrievalQuery",
    "RetrievalUsageContext",
    "VCE_MATH_SYNONYMS",
    "build_fts_query",
    "classify_query_intent",
    "extract_core_terms",
    "extract_math_structural_tokens",
    "extract_math_task_facets",
    "extract_polarity_flags",
    "extract_reasoning_retrieval_features",
    "extract_typed_math_ir_tokens",
    "question_search_document",
]
