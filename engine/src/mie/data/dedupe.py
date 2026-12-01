"""Multi-layer mathematical question deduplication (hash, shingle, skeleton, math AST)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from mie.data.schemas import CanonicalQuestion


def canonical_text_for_question(q: CanonicalQuestion) -> str:
    chunks = [q.stem]
    chunks.extend(p.text for p in q.parts)
    chunks.extend(q.options)
    return "\n".join(c for c in chunks if c)


def compute_content_hash(q: CanonicalQuestion) -> str:
    norm = re.sub(r"\s+", " ", canonical_text_for_question(q).lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def word_shingles(text: str, k: int = 5) -> set[str]:
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?", (text or "").lower())
    if len(words) < k:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def skeleton_shingles(text: str, k: int = 4) -> set[str]:
    stripped = re.sub(r"\\[a-zA-Z]+", " ", text or "")
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?", stripped.lower())
    masked = ["#" if (w[0].isdigit() or len(w) == 1) else w for w in words]
    if len(masked) < k:
        return {" ".join(masked)} if masked else set()
    return {" ".join(masked[i : i + k]) for i in range(len(masked) - k + 1)}


def jaccard_or_containment(a: set[str], b: set[str]) -> tuple[float, float]:
    if not a or not b:
        return 0.0, 0.0
    inter = len(a & b)
    return inter / len(a | b), inter / min(len(a), len(b))


@dataclass(frozen=True)
class DedupeMatch:
    matched_source_id: str
    reason: str
    text_similarity: float
    skeleton_similarity: float
    math_ast_similarity: float


class QuestionDeduplicator:
    """Detects exact, near-duplicate, and parameter-swapped copies across a corpus."""

    def __init__(
        self,
        text_threshold: float = 0.60,
        skeleton_threshold: float = 0.72,
    ) -> None:
        self.text_threshold = text_threshold
        self.skeleton_threshold = skeleton_threshold
        self._by_hash: dict[str, str] = {}
        self._shingles: dict[str, set[str]] = {}
        self._skeletons: dict[str, set[str]] = {}
        self._ast_sigs: dict[str, set[str]] = {}

    def index(self, questions: list[CanonicalQuestion]) -> None:
        for q in questions:
            txt = canonical_text_for_question(q)
            h = q.content_hash or compute_content_hash(q)
            self._by_hash[h] = q.source_id
            self._shingles[q.source_id] = word_shingles(txt)
            self._skeletons[q.source_id] = skeleton_shingles(txt)
            sigs = {op for rec in q.math_expressions for op in rec.operator_signature}
            self._ast_sigs[q.source_id] = sigs

    def check(self, candidate: CanonicalQuestion) -> DedupeMatch | None:
        txt = canonical_text_for_question(candidate)
        h = candidate.content_hash or compute_content_hash(candidate)
        if h in self._by_hash and self._by_hash[h] != candidate.source_id:
            return DedupeMatch(
                matched_source_id=self._by_hash[h],
                reason="exact_content_hash",
                text_similarity=1.0,
                skeleton_similarity=1.0,
                math_ast_similarity=1.0,
            )

        c_sh = word_shingles(txt)
        c_sk = skeleton_shingles(txt)
        c_ast = {op for rec in candidate.math_expressions for op in rec.operator_signature}

        best: DedupeMatch | None = None
        best_score = 0.0
        for sid, ref_sh in self._shingles.items():
            if sid == candidate.source_id:
                continue
            _, text_cont = jaccard_or_containment(c_sh, ref_sh)
            _, skel_cont = jaccard_or_containment(c_sk, self._skeletons.get(sid, set()))
            ast_jac, _ = jaccard_or_containment(c_ast, self._ast_sigs.get(sid, set()))
            if text_cont >= self.text_threshold or (
                skel_cont >= self.skeleton_threshold and len(c_sk) >= 6 and (not c_ast or ast_jac >= 0.70)
            ):
                score = max(text_cont, skel_cont)
                if score > best_score:
                    best_score = score
                    reason = "near_duplicate_text" if text_cont >= self.text_threshold else "template_clone_skeleton"
                    best = DedupeMatch(
                        matched_source_id=sid,
                        reason=reason,
                        text_similarity=round(text_cont, 4),
                        skeleton_similarity=round(skel_cont, 4),
                        math_ast_similarity=round(ast_jac, 4),
                    )
        return best
