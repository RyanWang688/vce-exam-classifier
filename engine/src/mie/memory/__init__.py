"""Module E: Persistent Learning & Memory Engine."""

from mie.memory.models import (
    CompiledGenerationContext,
    FailureCaseRecord,
    GovernanceViolationError,
    MemoryRule,
    RuleConflictError,
    RulePolarity,
    RuleScope,
    RuleStatus,
    TeacherPreferenceProfile,
    TeacherRevisionRecord,
    VerifiedStructurePattern,
)
from mie.memory.store import DEFAULT_SEED_RULES, PersistentMemoryEngine

__all__ = [
    "CompiledGenerationContext",
    "DEFAULT_SEED_RULES",
    "FailureCaseRecord",
    "GovernanceViolationError",
    "MemoryRule",
    "PersistentMemoryEngine",
    "RuleConflictError",
    "RulePolarity",
    "RuleScope",
    "RuleStatus",
    "TeacherPreferenceProfile",
    "TeacherRevisionRecord",
    "VerifiedStructurePattern",
]
