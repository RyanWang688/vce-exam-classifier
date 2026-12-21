"""Six-relationship mathematical question identity, non-destructive deduplication, and originality engine."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import StrEnum

from mie.data.schemas import CanonicalQuestion, StrictModel
from mie.math_engine.latex_parser import extract_latex_blocks

DEDUPE_ALGO_VERSION = "identity-graph-v2.1"

_PRESENTATION_MACRO_RE = re.compile(
    r"\\(?:displaystyle|textstyle|scriptstyle|left|right|big|Big|bigg|Bigg|quad|qquad|mathrm|text|textbf|textit|boldsymbol)\b|\\[,;!]"
)

# Non-mathematical exam layout / page furniture stripped ONLY during similarity comparison
_BOILERPLATE_RE = re.compile(
    r"(?:"
    r"you may write on this page if you need more space[^.\n]*\.?"
    r"|make sure to label each\s+answer carefully[^.\n]*\.?"
    r"|do not write in this area[^.\n]*\.?"
    r"|end of (?:section|question|examination|paper)[^.\n]*\.?"
    r"|turn over[^.\n]*\.?"
    r"|continued on next page[^.\n]*\.?"
    r"|\\textit\{continued\}"
    r"|\bquestion\s+\d+\s*(?:\([a-z]+\))*"
    r"|\[EQUATION OR OBJECT:\s*unreadable\]"
    r"|\(\s*\d+\s*marks?\s*\)"
    r")",
    re.I,
)

_VISUAL_DEPENDENT_RE = re.compile(
    r"\b(?:shown below|shown above|diagram below|graph above|following graph|diagram shows|not to scale)\b",
    re.I,
)

_LATEX_OP_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\\int\b|antiderivative|integrate"), "op_int"),
    (re.compile(r"\\frac\s*\{\s*d|\\mathrm\{d\}y|f'\(|derivative|differentiate"), "op_deriv"),
    (re.compile(r"\\frac\b|\\dfrac\b|\\tfrac\b"), "op_frac"),
    (re.compile(r"\\sqrt\b"), "op_sqrt"),
    (re.compile(r"\\sin\b|\\cos\b|\\tan\b"), "op_trig"),
    (re.compile(r"\\ln\b|\\log\b"), "op_log"),
    (re.compile(r"\\exp\b|e\^"), "op_exp"),
    (re.compile(r"\\lim\b"), "op_lim"),
    (re.compile(r"\\sum\b|\\binom\b"), "op_sum"),
    (re.compile(r"\\begin\{(?:[pb]?matrix|bmatrix|pmatrix)\}"), "op_matrix"),
    (re.compile(r"\\begin\{cases\}"), "op_cases"),
    (re.compile(r"\\Pr\b|\\mathrm\{Bi\}|\\sim"), "op_prob"),
    (re.compile(r"\\le|\\ge|\\neq|<|>"), "op_ineq"),
    (re.compile(r"\\mathbf\{[ijk]\}|\\vec\b"), "op_vector"),
]

_TASK_VERB_RE = re.compile(
    r"\b(differentiate|gradient|tangent|antiderivative|integrate|integral|area|domain|range|"
    r"inverse|solve|probability|expected|variance|mean|median|standard\s+deviation|"
    r"matrix|transition|residual|regression|theorem|prove|show\s+that|vector|modulus)\b",
    re.I,
)


def strip_exam_boilerplate_for_comparison(text: str) -> str:
    """Remove page-layout chrome and unreadable placeholders for similarity comparison without mutating stored text."""
    s = _BOILERPLATE_RE.sub(" ", text or "")
    s = re.sub(r"(?:^|[\s\n])[A-E]\.\s+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def canonical_text_for_question(q: CanonicalQuestion) -> str:
    chunks = [q.stem]
    chunks.extend(p.text for p in q.parts)
    chunks.extend(q.options)
    return "\n".join(c for c in chunks if c)


def is_substantive_for_identity(q: CanonicalQuestion) -> bool:
    """True only if question contains substantive non-boilerplate content without unreadable equation holes."""
    if q.input_type != "vce":
        return False
    raw = canonical_text_for_question(q)
    if "[EQUATION OR OBJECT: unreadable]" in raw:
        return False
    cleaned = strip_exam_boilerplate_for_comparison(raw)
    prose_only = re.sub(r"\\\(.*?\\\)|\\\[.*?\\\]|\\[a-zA-Z]+", " ", cleaned)
    prose_words = re.findall(r"[a-zA-Z]{2,}", prose_only)
    latex_blks = extract_latex_blocks(cleaned)
    has_ascii_math = bool(re.search(r"[=<>+\-*/^]", cleaned) and re.search(r"[a-zA-Z0-9]", cleaned))
    return len(prose_words) >= 4 or (len(prose_words) >= 1 and (len(latex_blks) >= 1 or has_ascii_math))


def has_visual_dependency(q: CanonicalQuestion) -> bool:
    txt = canonical_text_for_question(q)
    return bool(q.figure is not None or _VISUAL_DEPENDENT_RE.search(txt))


def compute_content_hash(q: CanonicalQuestion) -> str:
    raw_txt = strip_exam_boilerplate_for_comparison(canonical_text_for_question(q))
    norm = re.sub(r"\s+", " ", raw_txt.lower()).strip()
    if not norm:
        return hashlib.sha256(f"__empty__:{q.source_id}".encode()).hexdigest()
    # Preserve directional inequality & interval constraints in exact content hash
    c_sig = "|".join(sorted(extract_constraint_signature(q)))
    payload = f"{norm}||c:{c_sig}" if c_sig else norm
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_constraint_signature(q: CanonicalQuestion) -> set[str]:
    """Extract directional inequalities, interval closures, and domain set tokens to block false merges."""
    txt = strip_exam_boilerplate_for_comparison(canonical_text_for_question(q)).lower()
    sigs: set[str] = set()
    # Normalized inequalities with explicit orientation
    c_norm = txt.replace(r"\leq", "<=").replace(r"\geq", ">=").replace(r"\le", "<=").replace(r"\ge", ">=").replace(r"\neq", "!=").replace(r"\ne", "!=")
    for m in re.finditer(r"([a-z])\s*(<=|>=|!=|<|>)\s*(-?\d+(?:\.\d+)?)", c_norm):
        sigs.add(f"cmp:{m.group(1)}{m.group(2)}{m.group(3)}")
    if re.search(r"<=", c_norm):
        sigs.add("rel:le")
    elif "<" in re.sub(r"<=", "", c_norm):
        sigs.add("rel:lt")
    if re.search(r">=", c_norm):
        sigs.add("rel:ge")
    elif ">" in re.sub(r">=", "", c_norm):
        sigs.add("rel:gt")
    if "!=" in c_norm:
        sigs.add("rel:ne")
    for m in re.finditer(r"(\(|\[)\s*([^,\s\]\)]+)\s*,\s*([^,\s\]\)]+)\s*(\)|\])", c_norm):
        sigs.add(f"iv:{m.group(1)}{m.group(2)},{m.group(3)}{m.group(4)}")
    if r"\mathbb{r}^+" in txt or r"\mathbb{r}^{+}" in txt or "r^+" in c_norm:
        sigs.add("dom:r_pos")
    if r"\mathbb{r}^-" in txt or r"\mathbb{r}^{-}" in txt or "r^-" in c_norm:
        sigs.add("dom:r_neg")
    if r"\setminus" in txt or r"\backslash" in txt:
        sigs.add("set:setminus")
    return sigs


def parts_compatible_for_duplicate(qa: CanonicalQuestion, qb: CanonicalQuestion) -> bool:
    """Require matching part count, numeric literals, and part-level lexical similarity when sub-parts exist."""
    if not qa.parts and not qb.parts:
        return True
    if len(qa.parts) != len(qb.parts):
        return False
    for pa, pb in zip(qa.parts, qb.parts, strict=True):
        na = extract_numeric_literals(pa.text)
        nb = extract_numeric_literals(pb.text)
        if na != nb:
            return False
        wa = word_shingles(pa.text, k=3)
        wb = word_shingles(pb.text, k=3)
        if wa and wb:
            jacc, cont = jaccard_or_containment(wa, wb)
            if max(jacc, cont) < 0.72:
                return False
        elif re.sub(r"\s+", " ", pa.text.lower()).strip() != re.sub(r"\s+", " ", pb.text.lower()).strip():
            return False
    return True


def extract_math_operator_motifs(q: CanonicalQuestion) -> set[str]:
    """Extract mathematical operator + solving-target signature for structure comparison."""
    sigs: set[str] = set()
    for rec in q.math_expressions:
        sigs.update(rec.operator_signature)
    for frec in q.formula_records:
        if frec.math_object_kind:
            sigs.add(f"kind:{frec.math_object_kind}")
    txt = strip_exam_boilerplate_for_comparison(canonical_text_for_question(q))
    for pat, label in _LATEX_OP_MAP:
        if pat.search(txt):
            sigs.add(label)
    for m in _TASK_VERB_RE.finditer(txt):
        sigs.add(f"task:{m.group(1).lower()}")
    return sigs


def extract_numeric_literals(text: str) -> list[str]:
    """Extract normalized numbers from text/formulas to distinguish exact repeats from parameter swaps."""
    cleaned = strip_exam_boilerplate_for_comparison(text)
    cleaned = re.sub(r"\\[a-zA-Z]+", " ", cleaned)
    return re.findall(r"-?\d+(?:\.\d+)?", cleaned)


def word_shingles(text: str, k: int = 5) -> set[str]:
    cleaned = strip_exam_boilerplate_for_comparison(text)
    cleaned = _PRESENTATION_MACRO_RE.sub(" ", cleaned)
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?", cleaned.lower())
    if len(words) < k:
        return set()
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def _tokenize_math_aware(text: str) -> list[str]:
    s = strip_exam_boilerplate_for_comparison(text)
    # Preserve structural LaTeX commands instead of deleting them!
    s = re.sub(r"\\([a-zA-Z]+)", r" cmd_\1 ", s)
    tokens = re.findall(r"cmd_[a-zA-Z]+|[a-zA-Z]+|\d+(?:\.\d+)?", s.lower())
    out: list[str] = []
    for tok in tokens:
        if tok[0].isdigit():
            out.append("#num")
        elif tok.startswith("cmd_"):
            if tok in ("cmd_displaystyle", "cmd_left", "cmd_right", "cmd_quad", "cmd_mathrm", "cmd_text", "cmd_textbf"):
                continue
            out.append(tok)
        elif len(tok) == 1 and tok != "a":
            out.append("#var")
        else:
            out.append(tok)
    return out


def skeleton_shingles(text: str, k: int = 4) -> set[str]:
    """Build math-structure-preserving template shingles; drop degenerate all-placeholder shingles."""
    tokens = _tokenize_math_aware(text)
    if len(tokens) < k:
        return set()
    shingles: set[str] = set()
    for i in range(len(tokens) - k + 1):
        gram = tokens[i : i + k]
        # At least 2 informative (non-#num/#var) tokens required per shingle -> prevents '# # # #' black hole!
        informative = sum(1 for t in gram if not t.startswith("#"))
        if informative >= 2:
            shingles.add(" ".join(gram))
    return shingles


def jaccard_or_containment(a: set[str], b: set[str]) -> tuple[float, float]:
    if not a or not b:
        return 0.0, 0.0
    inter = len(a & b)
    jacc = inter / len(a | b)
    len_ratio = min(len(a), len(b)) / max(len(a), len(b))
    # Prevent short noisy subsets from swallowing unrelated long questions via raw min-containment
    bounded_cont = (inter / min(len(a), len(b))) * (1.0 if len_ratio >= 0.60 else len_ratio)
    return jacc, bounded_cont


class QuestionRelationshipType(StrEnum):
    """Explicit separation of the six mathematical data relationships."""

    RECORD_IDENTITY = "record_identity"
    EXACT_DUPLICATE = "exact_duplicate"
    NEAR_DUPLICATE = "near_duplicate"
    STRUCTURAL_SIMILARITY = "structural_similarity"
    TEMPLATE_FAMILY = "template_family"
    ORIGINALITY_ASSESSMENT = "originality_assessment"


class RecordIdentity(StrictModel):
    """Relationship A: Stable source identity & versioned content fingerprint."""

    source_id: str
    paper_id: str | None = None
    content_version_hash: str
    substantive_content: bool = True
    algo_version: str = DEDUPE_ALGO_VERSION


class RelationshipEdge(StrictModel):
    """Non-destructive, auditable, reversible relationship edge between two stored records."""

    edge_id: str
    source_id: str
    target_id: str
    relationship_type: QuestionRelationshipType
    status: str = "confirmed"  # confirmed | candidate | clustered
    confidence: float = 1.0
    match_method: str = ""
    rationale: str = ""
    algo_version: str = DEDUPE_ALGO_VERSION
    reversible: bool = True


class OriginalityAssessment(StrictModel):
    """Relationship F: Generation/assessment originality check (never deletes bank items)."""

    candidate_id: str
    max_text_similarity: float = 0.0
    max_skeleton_similarity: float = 0.0
    matched_reference_id: str | None = None
    originality_passed: bool = True
    risk_level: str = "low"  # low | moderate | high_copy_risk


class CorpusRelationshipGraph(StrictModel):
    """Full 6-relationship analysis result over a corpus batch (0% destructive deletion)."""

    algo_version: str = DEDUPE_ALGO_VERSION
    identities: list[RecordIdentity]
    edges: list[RelationshipEdge]
    canonical_representatives: dict[str, str]
    template_families: dict[str, str]
    exact_duplicate_groups: int = 0
    near_duplicate_links: int = 0
    template_family_count: int = 0
    structural_links: int = 0


@dataclass(frozen=True)
class DedupeMatch:
    matched_source_id: str
    reason: str
    text_similarity: float
    skeleton_similarity: float
    math_ast_similarity: float


def compute_record_identity(q: CanonicalQuestion) -> RecordIdentity:
    return RecordIdentity(
        source_id=q.source_id,
        paper_id=q.provenance.paper_id,
        content_version_hash=q.content_hash or compute_content_hash(q),
        substantive_content=is_substantive_for_identity(q),
    )


class QuestionDeduplicator:
    """Fast inverted-index deduplicator for generation/assembly novelty and exact/template checks."""

    def __init__(
        self,
        text_threshold: float = 0.72,
        skeleton_threshold: float = 0.76,
    ) -> None:
        self.text_threshold = text_threshold
        self.skeleton_threshold = skeleton_threshold
        self._by_hash: dict[str, str] = {}
        self._shingles: dict[str, set[str]] = {}
        self._skeletons: dict[str, set[str]] = {}
        self._ast_sigs: dict[str, set[str]] = {}
        self._substantive: dict[str, bool] = {}
        self._visual: dict[str, bool] = {}
        self._paper_ids: dict[str, str | None] = {}
        self._questions_by_id: dict[str, CanonicalQuestion] = {}
        self._word_inv: dict[str, list[str]] = defaultdict(list)
        self._skel_inv: dict[str, list[str]] = defaultdict(list)

    def index(self, questions: list[CanonicalQuestion]) -> None:
        for q in questions:
            sid = q.source_id
            txt = canonical_text_for_question(q)
            sub = is_substantive_for_identity(q)
            self._substantive[sid] = sub
            self._visual[sid] = has_visual_dependency(q)
            self._paper_ids[sid] = q.provenance.paper_id
            self._questions_by_id[sid] = q
            if not sub:
                self._shingles[sid] = set()
                self._skeletons[sid] = set()
                self._ast_sigs[sid] = set()
                continue
            h = q.content_hash or compute_content_hash(q)
            if h not in self._by_hash:
                self._by_hash[h] = sid
            w_sh = word_shingles(txt)
            sk_sh = skeleton_shingles(txt)
            self._shingles[sid] = w_sh
            self._skeletons[sid] = sk_sh
            self._ast_sigs[sid] = extract_math_operator_motifs(q)
            for sh in w_sh:
                self._word_inv[sh].append(sid)
            for sk in sk_sh:
                self._skel_inv[sk].append(sid)

    def check(self, candidate: CanonicalQuestion) -> DedupeMatch | None:
        if not is_substantive_for_identity(candidate):
            return None
        txt = canonical_text_for_question(candidate)
        h = candidate.content_hash or compute_content_hash(candidate)
        cand_vis = has_visual_dependency(candidate)
        if h in self._by_hash and self._by_hash[h] != candidate.source_id:
            ref_sid = self._by_hash[h]
            if not (cand_vis and self._visual.get(ref_sid) and self._paper_ids.get(ref_sid) != candidate.provenance.paper_id):
                return DedupeMatch(
                    matched_source_id=ref_sid,
                    reason="exact_content_hash",
                    text_similarity=1.0,
                    skeleton_similarity=1.0,
                    math_ast_similarity=1.0,
                )

        c_sh = word_shingles(txt)
        c_sk = skeleton_shingles(txt)
        c_ast = extract_math_operator_motifs(candidate)
        c_tasks = {t for t in c_ast if t.startswith("task:")}

        cand_counts: Counter[str] = Counter()
        for sh in sorted(c_sh, key=lambda x: len(self._word_inv.get(x, ())))[:24]:
            postings = self._word_inv.get(sh, ())
            if len(postings) > 80:
                continue
            for sid in postings:
                cand_counts[sid] += 1
        for sk in sorted(c_sk, key=lambda x: len(self._skel_inv.get(x, ())))[:24]:
            postings = self._skel_inv.get(sk, ())
            if len(postings) > 80:
                continue
            for sid in postings:
                cand_counts[sid] += 1

        best: DedupeMatch | None = None
        best_score = 0.0
        for sid, hit_cnt in cand_counts.most_common(40):
            if sid == candidate.source_id or hit_cnt < 2:
                continue
            ref_sh = self._shingles.get(sid, set())
            ref_sk = self._skeletons.get(sid, set())
            if len(ref_sk) < 8 and len(ref_sh) < 6:
                continue
            text_jacc, text_bcont = jaccard_or_containment(c_sh, ref_sh)
            skel_jacc, skel_bcont = jaccard_or_containment(c_sk, ref_sk)
            ref_ast = self._ast_sigs.get(sid, set())
            ref_tasks = {t for t in ref_ast if t.startswith("task:")}
            ast_jacc, _ = jaccard_or_containment(c_ast, ref_ast)

            # Never merge conflicting mathematical solving targets, domains, or incompatible sub-parts
            if c_tasks and ref_tasks and not (c_tasks & ref_tasks):
                continue
            ref_q = self._questions_by_id.get(sid)
            if ref_q is not None:
                c_con = extract_constraint_signature(candidate)
                r_con = extract_constraint_signature(ref_q)
                if (c_con or r_con) and c_con != r_con:
                    continue
                if not parts_compatible_for_duplicate(candidate, ref_q):
                    continue

            is_text_dup = len(c_sh) >= 5 and len(ref_sh) >= 5 and max(text_jacc, text_bcont) >= self.text_threshold and (
                not c_ast or not ref_ast or ast_jacc >= 0.55
            )
            is_skel_dup = (
                len(c_sk) >= 8
                and len(ref_sk) >= 8
                and max(skel_jacc, skel_bcont) >= self.skeleton_threshold
                and (not c_ast or not ref_ast or ast_jacc >= 0.60)
            )
            if is_text_dup or is_skel_dup:
                score = max(text_jacc, skel_jacc)
                if score > best_score:
                    best_score = score
                    reason = "near_duplicate_text" if is_text_dup else "template_clone_skeleton"
                    best = DedupeMatch(
                        matched_source_id=sid,
                        reason=reason,
                        text_similarity=round(max(text_jacc, text_bcont), 4),
                        skeleton_similarity=round(max(skel_jacc, skel_bcont), 4),
                        math_ast_similarity=round(ast_jacc, 4),
                    )
        return best


class CorpusRelationshipAnalyzer:
    """Order-independent, non-destructive analyzer constructing all 6 mathematical relationships."""

    def __init__(self, *, algo_version: str = DEDUPE_ALGO_VERSION) -> None:
        self.algo_version = algo_version

    def analyze(self, questions: list[CanonicalQuestion]) -> CorpusRelationshipGraph:
        ordered = sorted(questions, key=lambda q: q.source_id)
        identities = [compute_record_identity(q) for q in ordered]
        by_id = {q.source_id: q for q in ordered}

        edges: list[RelationshipEdge] = []
        canonical_reps: dict[str, str] = {}
        template_families: dict[str, str] = {}

        # Relationship B: Order-independent Exact Duplicate equivalence classes (sorted canonical rep)
        hash_groups: dict[str, list[CanonicalQuestion]] = defaultdict(list)
        substantive_qs: list[CanonicalQuestion] = []
        for q in ordered:
            if not is_substantive_for_identity(q):
                canonical_reps[q.source_id] = q.source_id
                continue
            substantive_qs.append(q)
            h = q.content_hash or compute_content_hash(q)
            hash_groups[h].append(q)

        exact_groups = 0
        for _h, grp in sorted(hash_groups.items()):
            # Group strictly within split_set and visual dependency scope so VAL never owns DEV representatives
            sub_groups: dict[str, list[CanonicalQuestion]] = defaultdict(list)
            splits_seen: set[str] = set()
            for item in grp:
                splits_seen.add(item.split_set.value)
                if has_visual_dependency(item):
                    sub_groups[f"{item.split_set.value}:vis:{item.provenance.paper_id or item.source_id}"].append(item)
                else:
                    sub_groups[f"{item.split_set.value}:nonvis"].append(item)
            split_reps: list[tuple[str, str]] = []
            for _gk, sub_list in sorted(sub_groups.items()):
                rep_id = min(x.source_id for x in sub_list)
                split_reps.append((sub_list[0].split_set.value, rep_id))
                for item in sub_list:
                    canonical_reps[item.source_id] = rep_id
                if len(sub_list) > 1:
                    exact_groups += 1
                    for item in sub_list:
                        if item.source_id == rep_id:
                            continue
                        edges.append(
                            RelationshipEdge(
                                edge_id=f"exact:{item.source_id}->{rep_id}",
                                source_id=item.source_id,
                                target_id=rep_id,
                                relationship_type=QuestionRelationshipType.EXACT_DUPLICATE,
                                status="confirmed",
                                confidence=1.0,
                                match_method="normalized_content_sha256",
                                rationale="Exact normalized text+LaTeX match within split with non-visual substantive content.",
                                algo_version=self.algo_version,
                            )
                        )
            if len(splits_seen) > 1 and len(split_reps) > 1:
                sp_a, r_a = split_reps[0]
                for sp_b, r_b in split_reps[1:]:
                    if sp_a != sp_b:
                        a_id, b_id = sorted((r_a, r_b))
                        edges.append(
                            RelationshipEdge(
                                edge_id=f"xsplit:{a_id}->{b_id}",
                                source_id=a_id,
                                target_id=b_id,
                                relationship_type=QuestionRelationshipType.STRUCTURAL_SIMILARITY,
                                status="audit_only",
                                confidence=1.0,
                                match_method="cross_split_homology_audit",
                                rationale="Identical content hash across separate dataset splits; kept strictly split-isolated.",
                                algo_version=self.algo_version,
                            )
                        )

        # Relationships C (NearDuplicate), D (StructuralSimilarity), E (TemplateFamily) via inverted blocking
        word_map: dict[str, set[str]] = {}
        skel_map: dict[str, set[str]] = {}
        motif_map: dict[str, set[str]] = {}
        nums_map: dict[str, tuple[str, ...]] = {}
        con_map: dict[str, set[str]] = {}
        word_inv: dict[str, list[str]] = defaultdict(list)
        skel_inv: dict[str, list[str]] = defaultdict(list)
        motif_sig_groups: dict[str, list[str]] = defaultdict(list)

        for q in substantive_qs:
            sid = q.source_id
            txt = canonical_text_for_question(q)
            w_sh = word_shingles(txt)
            sk_sh = skeleton_shingles(txt)
            motifs = extract_math_operator_motifs(q)
            word_map[sid] = w_sh
            skel_map[sid] = sk_sh
            motif_map[sid] = motifs
            nums_map[sid] = tuple(extract_numeric_literals(txt))
            con_map[sid] = extract_constraint_signature(q)
            for sh in w_sh:
                word_inv[sh].append(sid)
            for sk in sk_sh:
                skel_inv[sk].append(sid)
            if len(motifs) >= 2:
                msig = hashlib.sha256("|".join(sorted(motifs)).encode("utf-8")).hexdigest()[:12]
                motif_sig_groups[msig].append(sid)

        seen_pairs: set[tuple[str, str]] = set()
        near_dup_links = 0
        struct_links = 0
        for q in substantive_qs:
            sid_a = q.source_id
            rep_a = canonical_reps.get(sid_a, sid_a)
            cand_hits: Counter[str] = Counter()
            for sh in sorted(word_map[sid_a], key=lambda x: len(word_inv[x]))[:24]:
                postings = word_inv[sh]
                if len(postings) > 80:
                    continue
                for sid_b in postings:
                    if sid_b > sid_a:
                        cand_hits[sid_b] += 1
            for sk in sorted(skel_map[sid_a], key=lambda x: len(skel_inv[x]))[:24]:
                postings = skel_inv[sk]
                if len(postings) > 80:
                    continue
                for sid_b in postings:
                    if sid_b > sid_a:
                        cand_hits[sid_b] += 1

            for sid_b, cnt in cand_hits.most_common(12):
                if cnt < 3:
                    continue
                qb = by_id[sid_b]
                if qb.split_set != q.split_set:
                    continue  # Never form near-dup or template clusters across dev/val split boundaries
                if canonical_reps.get(sid_b, sid_b) == rep_a:
                    continue  # Already exact duplicates
                pair = (sid_a, sid_b)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)

                w_jacc, w_cont = jaccard_or_containment(word_map[sid_a], word_map[sid_b])
                sk_jacc, sk_cont = jaccard_or_containment(skel_map[sid_a], skel_map[sid_b])
                m_a, m_b = motif_map[sid_a], motif_map[sid_b]
                t_a = {t for t in m_a if t.startswith("task:")}
                t_b = {t for t in m_b if t.startswith("task:")}
                ast_jacc, _ = jaccard_or_containment(m_a, m_b)

                # Conflicting solving targets, directional domain constraints, or incompatible sub-parts -> NEVER near-duplicate
                con_a, con_b = con_map[sid_a], con_map[sid_b]
                constraints_equal = not ((con_a or con_b) and con_a != con_b)
                parts_ok = parts_compatible_for_duplicate(q, qb)
                if (t_a and t_b and not (t_a & t_b)) or not constraints_equal or not parts_ok:
                    if ast_jacc >= 0.50 or max(sk_jacc, sk_cont) >= 0.70:
                        reason_m = (
                            "math_operator_motif"
                            if (t_a and t_b and not (t_a & t_b))
                            else ("shared_stem_distinct_constraints" if not constraints_equal else "shared_stem_distinct_subparts")
                        )
                        edges.append(
                            RelationshipEdge(
                                edge_id=f"struct:{sid_a}->{sid_b}",
                                source_id=sid_a,
                                target_id=sid_b,
                                relationship_type=QuestionRelationshipType.STRUCTURAL_SIMILARITY,
                                status="linked",
                                confidence=round(max(ast_jacc, sk_jacc), 4),
                                match_method=reason_m,
                                rationale=f"Separated via {reason_m}: shared template/stem with distinct target, domain, or sub-parts.",
                                algo_version=self.algo_version,
                            )
                        )
                        struct_links += 1
                    continue

                vis_pair = has_visual_dependency(q) or has_visual_dependency(qb)
                # Distinguish Near-Duplicate (same numbers/formula re-typeset) vs Template Family (changed numbers/parameters)
                same_nums = nums_map[sid_a] == nums_map[sid_b]
                math_ast_ok = not m_a or not m_b or ast_jacc >= 0.60
                high_text_dup = max(w_jacc, w_cont) >= 0.72 and math_ast_ok
                high_fmt_dup = len(skel_map[sid_a]) >= 6 and len(skel_map[sid_b]) >= 6 and max(sk_jacc, sk_cont) >= 0.88 and (
                    not m_a or not m_b or ast_jacc >= 0.65
                )
                if same_nums and not vis_pair and (high_text_dup or high_fmt_dup):
                    near_dup_links += 1
                    edges.append(
                        RelationshipEdge(
                            edge_id=f"near:{sid_a}->{sid_b}",
                            source_id=sid_a,
                            target_id=sid_b,
                            relationship_type=QuestionRelationshipType.NEAR_DUPLICATE,
                            status="confirmed" if (w_jacc >= 0.78 or sk_jacc >= 0.90) else "candidate",
                            confidence=round(max(w_jacc, w_cont, sk_jacc), 4),
                            match_method="shingle_plus_math_ir_and_constants" if high_text_dup else "skeleton_and_constants_retypeset",
                            rationale="High prose+formula match with matching numeric constants and constraints across typesetting/publishers.",
                            algo_version=self.algo_version,
                        )
                    )
                elif len(skel_map[sid_a]) >= 8 and len(skel_map[sid_b]) >= 8 and max(sk_jacc, sk_cont) >= 0.76 and math_ast_ok:
                    if vis_pair and same_nums:
                        near_dup_links += 1
                        edges.append(
                            RelationshipEdge(
                                edge_id=f"near_cand:{sid_a}->{sid_b}",
                                source_id=sid_a,
                                target_id=sid_b,
                                relationship_type=QuestionRelationshipType.NEAR_DUPLICATE,
                                status="candidate",
                                confidence=round(sk_jacc * 0.75, 4),
                                match_method="visual_stem_candidate_review",
                                rationale="Similar visual-dependent stem with identical numeric constants; requires crop comparison before confirming.",
                                algo_version=self.algo_version,
                            )
                        )
                    else:
                        # Parameter-variant Template Family (MUST retain both independently!)
                        fam_id = f"tfam-{hashlib.sha256('|'.join(sorted(skel_map[sid_a] & skel_map[sid_b])).encode()).hexdigest()[:10]}"
                        template_families.setdefault(sid_a, fam_id)
                        template_families.setdefault(sid_b, fam_id)
                        edges.append(
                            RelationshipEdge(
                                edge_id=f"tfam:{sid_a}->{sid_b}",
                                source_id=sid_a,
                                target_id=sid_b,
                                relationship_type=QuestionRelationshipType.TEMPLATE_FAMILY,
                                status="clustered",
                                confidence=round(max(sk_jacc, sk_cont), 4),
                                match_method="math_aware_skeleton_and_operator_family",
                                rationale=f"Shared structural template family {fam_id} with distinct parameters.",
                                algo_version=self.algo_version,
                            )
                        )

        structural_total = sum(
            1 for e in edges if e.relationship_type == QuestionRelationshipType.STRUCTURAL_SIMILARITY
        )
        return CorpusRelationshipGraph(
            algo_version=self.algo_version,
            identities=identities,
            edges=edges,
            canonical_representatives=canonical_reps,
            template_families=template_families,
            exact_duplicate_groups=exact_groups,
            near_duplicate_links=near_dup_links,
            template_family_count=len(set(template_families.values())),
            structural_links=structural_total,
        )


def assess_generation_originality(
    candidate: CanonicalQuestion,
    references: list[CanonicalQuestion],
    *,
    copy_threshold: float = 0.72,
) -> OriginalityAssessment:
    """Relationship F: Assess generated question novelty against retrieved references without deleting references."""
    ded = QuestionDeduplicator(text_threshold=copy_threshold, skeleton_threshold=0.80)
    ded.index(references)
    m = ded.check(candidate)
    if m is None:
        return OriginalityAssessment(candidate_id=candidate.source_id, originality_passed=True, risk_level="low")
    high_risk = m.text_similarity >= copy_threshold or m.reason == "exact_content_hash"
    return OriginalityAssessment(
        candidate_id=candidate.source_id,
        max_text_similarity=m.text_similarity,
        max_skeleton_similarity=m.skeleton_similarity,
        matched_reference_id=m.matched_source_id,
        originality_passed=not high_risk,
        risk_level="high_copy_risk" if high_risk else "moderate",
    )
