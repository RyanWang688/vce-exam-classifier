"""Phase VIII PROMETHEUS — Neuro-Symbolic & Educational Foundation Intelligence Core."""

from mie.prometheus.educator import (
    CurriculumAlignmentReport,
    PedagogicalQualityReport,
    StudentDiagnosisReport,
    VceEducationalIntelligence,
)
from mie.prometheus.runtime import (
    BUILTIN_MODEL_SPECS,
    DEFAULT_GGUF_DIR,
    DEFAULT_LLAMA_SERVER_PATH,
    ChatCompletionResult,
    LocalFoundationClient,
    LocalLlamaServerManager,
    LocalModelSpec,
    LoopbackSecurityError,
    encode_image_data_url,
    load_local_manifest,
    query_gpu_memory_mib,
    split_thinking_and_content,
    validate_loopback_url,
)
from mie.prometheus.solver import (
    PrometheusNeuroSymbolicSolver,
    PrometheusSolveTelemetry,
)

__all__ = [
    "BUILTIN_MODEL_SPECS",
    "DEFAULT_GGUF_DIR",
    "DEFAULT_LLAMA_SERVER_PATH",
    "ChatCompletionResult",
    "CurriculumAlignmentReport",
    "LocalFoundationClient",
    "LocalLlamaServerManager",
    "LocalModelSpec",
    "LoopbackSecurityError",
    "PedagogicalQualityReport",
    "PrometheusNeuroSymbolicSolver",
    "PrometheusSolveTelemetry",
    "StudentDiagnosisReport",
    "VceEducationalIntelligence",
    "encode_image_data_url",
    "load_local_manifest",
    "query_gpu_memory_mib",
    "split_thinking_and_content",
    "validate_loopback_url",
]
