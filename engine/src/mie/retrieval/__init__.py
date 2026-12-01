"""Module D: Enterprise Hybrid Mathematical Retrieval Engine."""

from mie.retrieval.engine import (
    EmbeddingProviderPort,
    HybridMathRetrievalEngine,
    LocalSVDEmbeddingProvider,
    RetrievalHit,
    RetrievalQuery,
)
from mie.retrieval.math_features import (
    VCE_MATH_SYNONYMS,
    build_fts_query,
    extract_math_structural_tokens,
    question_search_document,
)

__all__ = [
    "EmbeddingProviderPort",
    "HybridMathRetrievalEngine",
    "LocalSVDEmbeddingProvider",
    "RetrievalHit",
    "RetrievalQuery",
    "VCE_MATH_SYNONYMS",
    "build_fts_query",
    "extract_math_structural_tokens",
    "question_search_document",
]
