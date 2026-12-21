"""Open only manifest-authorised, per-paper TITAN banks and their linked assets."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

SPLIT_SHA = "40731c7fc1717bee89ad5d9f81d05b3d20e4a29597b6e1aadccb89c8925efc38"
TITAN_COMMIT = "100c8b9ae97dc82f4016ae9f76ea69b90775cb5a"
# This source policy is local research only. The public report carries aggregates.
POLICY = "vcaa-dev-mathematical-methods/local-research-only"
# These Dev PDFs are individually SHA-verified official 2023 sample-question booklets.
SAMPLE_BOOKLETS = frozenset({
    "bc21ae7585b28aad524b316136234058085d52dca81515d52f2518ba1249724d",
    "67f7eda3c683a176d839b33ccc8306265b5d54a13992b5d593bae2d0732d79c9",
})


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class DevPaper:
    sha: str
    family: str
    year: int
    exam: str
    role: str


class DevCorpus:
    expected_commit = TITAN_COMMIT

    def __init__(self, split: Path, root: Path):
        raw = split.read_bytes()
        if sha256(raw).hexdigest() != SPLIT_SHA:
            raise ValueError("Expected the frozen Split v4 manifest.")
        manifest = json.loads(raw)
        self.root = root.resolve()
        run = load_json(self.root / "_run.json")
        self.parser = run["served_commit"]
        if (run["integrity"] != "ok" or run["split_sha256"] != SPLIT_SHA
                or self.parser != self.expected_commit):
            raise ValueError("Expected the pinned TITAN run and Split v4 provenance.")
        # Only this allowlist reaches per-paper I/O. In particular, no mixed JSONL scan.
        self.entries = tuple(
            DevPaper(p["sha"], p["family"], p["year"], p["exam"],
                     "official-sample" if p["sha"] in SAMPLE_BOOKLETS else p["input_type"])
            for p in manifest["papers"]
            if p["set"]=="dev" and p["publisher"]=="vcaa"
            and p["subject_hint"]=="Mathematical Methods"
            and p["input_type"] in {"vce","non_exam:report"}
        )
        if any(not re.fullmatch(r"[0-9a-f]{64}", p.sha) for p in self.entries):
            raise ValueError("Malformed Dev paper identity.")
        if len({p.sha[:12] for p in self.entries}) != len(self.entries):
            raise ValueError("Ambiguous Dev paper prefix.")
        self.allowed = {p.sha:p for p in self.entries if p.role=="vce"}

    def path(self, paper, name):
        if self.allowed.get(paper.sha)!=paper:
            raise ValueError("Paper is outside the official Dev question allowlist.")
        if Path(name).name!=name or not name.startswith(paper.sha[:12]):
            raise ValueError("Asset is outside its paper scope.")
        target=(self.root/name).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("Linked asset leaves the frozen extraction directory.")
        return target

    def open_paper(self, paper):
        path = self.path(paper,paper.sha[:12]+".bank.json")
        bank = load_json(path)
        meta = bank["paper"]
        if (meta["paper_id"] != paper.sha or meta["subject"] != "Mathematical Methods"
                or meta["year"] != paper.year
                or not str(meta.get("publisher","")).lower().startswith("vcaa")):
            raise ValueError("TITAN bank identity differs from its Dev manifest record.")
        return bank

    def linked_asset(self, paper, assets, key, owner=None):
        asset=assets.get(key)
        if not asset or not asset.get("file") or (owner is not None and asset.get("owner")!=owner):
            return None
        try:
            path=self.path(paper,asset["file"])
        except ValueError:
            return None
        return path if path.is_file() and path.stat().st_size>0 else None


class Atlas106(DevCorpus):
    """Separate version for new research. Never used as a base74 fallback."""
    expected_commit = "10e42b34d1525b8ec62eea451d6813fbab41f3dc"

    def __init__(self, split, root):
        super().__init__(split, root)
        if sha256((self.root / "_run.json").read_bytes()).hexdigest() != (
            "872224980c676e152716c53e7b7cacffe956665e246610d97cd4d289a845a6c1"
        ):
            raise ValueError("Expected authenticated base106 run metadata.")
