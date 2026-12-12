"""In-memory research consumer of TITAN occurrence deltas, scoped to one frozen export."""

import re


class Dependencies:
    def __init__(self, records):
        self.parents = {}
        self.stale = set()
        self.anchors = {}
        self.commits = {}
        for r in records:
            rid = r["record_id"]
            sha = r["document"]["sha256"]
            if (
                not re.fullmatch("[0-9a-f]{64}", sha)
                or not rid.startswith(sha[:12] + ":")
                or r["contract"] != "question-record/v1"
                or r["contract_minor"] != 2
                or r["dataset"]["set"] != "dev"
                or rid in self.parents
            ):
                raise ValueError("record identity")
            self.parents[rid] = set()
            self.commits[rid] = (sha, r["parser"]["commit"])
            for f in r["formulas"]:
                key = f["occurrence_id"]
                if key in self.anchors or not key.startswith(sha[:16] + ":"):
                    raise ValueError("ambiguous occurrence")
                self.anchors[key] = (rid, f["content_fingerprint"])

    def bind(self, key, parents):
        if (
            key in self.parents
            or not parents
            or not parents <= self.parents.keys()
            or parents & self.stale
        ):
            raise ValueError("unavailable dependency")
        self.parents[key] = set(parents)

    def apply(self, events):
        # Invalidate the entire region even on insertions. Do not rebind by formula text.
        try:
            for e in events:
                key = e["occurrence_id"]
                rid = e["record_id"]
                kind = e["event"]
                sha, commit = self.commits[rid]
                if (
                    e["set"] != "dev"
                    or e["from"]["parser_commit"] != commit
                    or not key.startswith(sha[:16] + ":")
                ):
                    raise ValueError("scope")
                if kind == "inserted":
                    if (
                        key in self.anchors
                        or e["from"]["content_fingerprint"] is not None
                    ):
                        raise ValueError("insert conflict")
                elif kind not in (
                    "corrected",
                    "withdrawn",
                    "revoked",
                ) or self.anchors.get(key) != (rid, e["from"]["content_fingerprint"]):
                    raise ValueError("source drift")
                self.stale.add(rid)
            for node, parents in self.parents.items():
                if parents & self.stale:
                    self.stale.add(node)
        except Exception:
            self.stale.update(self.parents)
            raise
