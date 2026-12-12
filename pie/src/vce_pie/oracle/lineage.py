"""In-memory research consumer of TITAN occurrence deltas, scoped to one frozen export."""

import re


class Dependencies:
    def __init__(self, records):
        self.parents = {}
        self.stale = set()
        self.revoked_libraries = set()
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

    def review_glyph(self, record, revocations):
        """Proposal probe only. A positive result never authorises substitution."""
        try:
            sha = record["paper_sha256"]
            affected = {rid for rid, (doc, _) in self.commits.items() if doc == sha}
            if (
                record["schema"] != "glyph-evidence/v2"
                or not affected
                or record["producer"]["engine"] != "TITAN"
            ):
                raise ValueError("glyph scope")
            if (
                record["coord"] != "pdf-user-space-y-up"
                or type(record["page"]) is not int
                or record["page"] < 1
            ):
                raise ValueError("glyph coordinates")
            revoked = self.revoked_libraries
            for item in revocations:
                if (
                    not re.fullmatch("[a-f0-9]{64}", item["library_sha"])
                    or not item["reason"]
                    or not item["date"]
                ):
                    raise ValueError("revocation")
                revoked.add("witness-lib@" + item["library_sha"])
            status = record["status"]
            library = (record.get("witness") or {}).get("library")
            if status == "revoked" or record.get("revoked") or library in revoked:
                state = "revoked"
            elif status == "conflict" or record.get("conflict"):
                state = "conflict"
            elif status in {
                "char_identity_confirmed",
                "structure_confirmed",
                "question_confirmed",
                "page_visual_confirmed",
            }:
                ink = record["render"]
                # The prose requires render.page but the example only supplies page.
                if (
                    ink.get("page") != record["page"]
                    or ink["dpi"] != 216
                    or not 0 <= ink["dist"] <= 0.30
                    or not record["drawing_key"]
                ):
                    state = "insufficient_evidence"
                else:
                    state = "visual_review_only"
            else:
                state = "insufficient_evidence"
            if state != "visual_review_only":
                self.stale.update(affected)
                self.apply([])
            return state
        except Exception:
            self.stale.update(self.parents)
            raise
