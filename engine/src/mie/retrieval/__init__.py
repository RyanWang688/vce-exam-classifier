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
    extract_polarity_flags,
    extract_typed_math_ir_tokens,
    question_search_document,
)

__all__ = [
    "EmbeddingProviderPort",
    "HybridMathRetrievalEngine",
    "LocalSVDEmbeddingProvider",
    "QueryIntent",
    "RetrievalHit",
    "RetrievalQuery",
    "RetrievalUsageContext",
    "VCE_MATH_SYNONYMS",
    "build_fts_query",
    "classify_query_intent",
    "extract_core_terms",
    "extract_math_structural_tokens",
    "extract_polarity_flags",
    "extract_typed_math_ir_tokens",
    "question_search_document",
]
