#!/usr/bin/env python3
"""Snapshot housekeeping for D:\\workshop\\vce-bank (compare -> publish -> prune).

Every headless run (tools/corpus/headless-run.mjs) writes a whole new snapshot folder (base100, base101, ...)
with ~1,250 json files and ~16,000 images. This script keeps the disk from filling up:

  disk-check  free space on the bank's drive: warning below 20 GB; with --for-new-run, exit 4 below 5 GB
  compare     newest snapshot vs the one before it -> <snapshot>/_report.md + _report.json
  publish     copy the newest snapshot's json into the data repository (D:\\workshop\\vce-bank-data),
              write reports/<name>.md/.json and a CHANGELOG line, commit, git push.
              Only after a successful push is the snapshot recorded in vce-bank\\.published
  prune       delete snapshot folders beyond the newest KEEP_LATEST, never a pinned one (.keep), never an
              unpublished one, never one touched in the last 2 hours or still running (_run.lock);
              then delete _assets files no remaining snapshot references
  run         all of the above in order (what headless-run.mjs calls when a run ends)

Deleting is a dry run unless --apply is given or .housekeeping.json says "prune_apply": true.

Question text is NOT published by default: bank json is reduced to structure and metadata, with a sha256 per
question text so changes still show up as modified questions. Set "publish_full_text": true in
.housekeeping.json only if the exam text may go into the data repository.

Usage (repo root):
  python tools/snapshot_housekeeping.py run [--latest base104] [--apply]
  python tools/snapshot_housekeeping.py prune --dry-run
  python tools/snapshot_housekeeping.py publish --backfill      # publish every unpublished snapshot, oldest first
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_BANK_ROOT = Path(r"D:\workshop\vce-bank")
DEFAULT_DATA_REPO = Path(r"D:\workshop\vce-bank-data")
KEEP_LATEST = 3
MIN_AGE_HOURS = 2.0
WARN_FREE_GB = 20.0
REFUSE_FREE_GB = 5.0
MAX_FILE_MB = 50.0
REPO_ROOT = Path(__file__).resolve().parent.parent

# Question fields that carry no exam text; everything else in a question is dropped unless full text is allowed.
SAFE_QUESTION_FIELDS = (
    "source_id", "question_number", "section", "marks", "topic", "topic_fit", "alternative_topics", "question_type",
    "difficulty", "difficulty_source", "facility", "confidence", "confirmed", "edited", "schema_version", "paper_id",
    "subject", "unit", "page", "marks_mismatch", "review_reasons", "crop_flags", "crop_edited", "snapshot_asset", "crop",
    "heading_box", "adapted_from",
)
SAFE_PAPER_FIELDS = ("schema_version", "paper_id", "subject", "unit", "year", "publisher", "paper_title", "paper_type")
RESULT_METRICS = ("n", "marks", "noMarks", "noSnapshot", "review", "other", "cropFlags")
WORSE_IF_UP = ("review", "noMarks", "noSnapshot", "cropFlags")


class HousekeepingError(Exception):
    pass


def log(msg: str = "") -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------- config / paths

def allowed_root(root: Path) -> bool:
    """Only D:\\workshop\\vce-bank may be pruned (tests set VCE_HOUSEKEEPING_ALLOW_ROOT to their temp folder)."""
    root = root.resolve()
    allowed = [DEFAULT_BANK_ROOT.resolve()]
    if os.environ.get("VCE_HOUSEKEEPING_ALLOW_ROOT"):
        allowed.append(Path(os.environ["VCE_HOUSEKEEPING_ALLOW_ROOT"]).resolve())
    return any(os.path.normcase(str(root)) == os.path.normcase(str(a)) for a in allowed)


def load_config(root: Path) -> dict:
    f = root / ".housekeeping.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:  # a broken config must not silently enable deleting
            raise HousekeepingError(f"{f} is not valid json: {e}")
    return {}


def read_lines(f: Path) -> list[str]:
    if not f.exists():
        return []
    return [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")]


def is_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    is_junction = getattr(p, "is_junction", None)
    if is_junction and is_junction():
        return True
    try:  # FILE_ATTRIBUTE_REPARSE_POINT on Windows (python < 3.12 has no is_junction)
        return bool(os.lstat(p).st_file_attributes & 0x400)  # type: ignore[attr-defined]
    except AttributeError:
        return False


# ---------------------------------------------------------------- snapshots

class Snapshot:
    def __init__(self, path: Path):
        self.path = path
        self.name = path.name
        self.run = {}
        rj = path / "_run.json"
        if rj.exists():
            try:
                self.run = json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                self.run = {}

    @property
    def time(self) -> float:
        d = self.run.get("date")
        if d:
            try:
                return dt.datetime.fromisoformat(d.replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass
        return self.path.stat().st_mtime

    @property
    def commit(self) -> str:
        return str(self.run.get("served_commit") or self.run.get("version") or "unknown")

    @property
    def running(self) -> bool:
        return (self.path / "_run.lock").exists()

    def last_touched(self) -> float:
        ts = [self.path.stat().st_mtime]
        for f in ("_run.json", "_run.lock"):
            if (self.path / f).exists():
                ts.append((self.path / f).stat().st_mtime)
        return max(ts)

    def files(self, suffix: str) -> list[Path]:
        return sorted(self.path.glob(f"*{suffix}"))


def list_snapshots(root: Path) -> list[Snapshot]:
    """Snapshot folders directly under the bank root, oldest first."""
    out = []
    for p in root.iterdir():
        if not p.is_dir() or p.name.startswith(("_", ".")) or is_link(p):
            continue
        if (p / "_run.json").exists() or (p / "_run.lock").exists() or any(p.glob("*.bank.json")):
            out.append(Snapshot(p))
    return sorted(out, key=lambda s: (s.time, s.name))


def find_snapshot(root: Path, name: str | None) -> tuple[Snapshot, Snapshot | None]:
    snaps = [s for s in list_snapshots(root) if not s.running]
    if not snaps:
        raise HousekeepingError(f"no finished snapshot under {root}")
    if name:
        idx = next((i for i, s in enumerate(snaps) if s.name == name), None)
        if idx is None:
            raise HousekeepingError(f"snapshot {name} not found (or still running) under {root}")
    else:
        idx = len(snaps) - 1
    return snaps[idx], (snaps[idx - 1] if idx > 0 else None)


def split_sets(snap: Snapshot) -> dict[str, str]:
    """paper key (sha[:12]) -> dev/val/... from the split file the run used; val is reported as counts only."""
    argv = snap.run.get("argv") or []
    if "--split" not in argv:
        return {}
    sp = Path(argv[argv.index("--split") + 1])
    for cand in (sp, REPO_ROOT / sp, Path(str(snap.run.get("served_root") or "")) / sp):
        if cand.is_file():
            try:
                papers = json.loads(cand.read_text(encoding="utf-8")).get("papers") or []
            except Exception:
                return {}
            return {str(p.get("sha", ""))[:12]: str(p.get("set", "?")) for p in papers}
    return {}


# ---------------------------------------------------------------- compare

def question_text(q: dict) -> str:
    return (q.get("text") or "") + "\n" + "\n".join(f"[{p.get('label')}] {p.get('text') or ''}" for p in (q.get("sub_parts") or []))


def load_bank(snap: Snapshot) -> dict[str, dict]:
    """question id (paperkey:source_id) -> {hash, set-independent fields}"""
    qs = {}
    for f in snap.files(".bank.json"):
        key = f.name[: -len(".bank.json")]
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        seen: dict[str, int] = {}
        for i, q in enumerate(b.get("questions") or []):
            sid = q.get("source_id") or f"{q.get('section')}-{q.get('question_number')}"
            seen[sid] = seen.get(sid, 0) + 1
            if seen[sid] > 1:  # the same source_id can occur twice in one paper; keep both
                sid = f"{sid}#{seen[sid]}"
            body = {k: v for k, v in q.items() if k != "snapshot_path"}
            qs[f"{key}:{sid}"] = {"key": key, "hash": hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()}
    return qs


def load_results(snap: Snapshot) -> dict[str, dict]:
    out = {}
    for f in snap.files(".result.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out[f.name[: -len(".result.json")]] = r
    return out


def totals(results: dict[str, dict]) -> dict:
    t = {m: sum(int(r.get(m) or 0) for r in results.values()) for m in RESULT_METRICS}
    t["papers"] = len(results)
    t["error_papers"] = sum(1 for r in results.values() if r.get("error"))
    t["warning_papers"] = sum(1 for r in results.values() if r.get("warning"))
    # 免复核率: share of questions the pipeline did not flag for review (the result files have no accuracy field)
    t["no_review_rate"] = round(100.0 * (1 - t["review"] / t["n"]), 1) if t["n"] else None
    return t


def paper_verdict(a: dict, b: dict) -> str:
    if bool(a.get("error")) != bool(b.get("error")):
        return "worse" if b.get("error") else "better"
    up = [m for m in WORSE_IF_UP if int(b.get(m) or 0) > int(a.get(m) or 0)]
    down = [m for m in WORSE_IF_UP if int(b.get(m) or 0) < int(a.get(m) or 0)]
    if up and not down:
        return "worse"
    if down and not up:
        return "better"
    return "mixed" if up else "same"


def compare(cur: Snapshot, prev: Snapshot | None) -> dict:
    sets = split_sets(cur)
    nb, nr = load_bank(cur), load_results(cur)
    ob = load_bank(prev) if prev else {}
    orr = load_results(prev) if prev else {}
    added = sorted(set(nb) - set(ob))
    removed = sorted(set(ob) - set(nb))
    modified = sorted(k for k in set(nb) & set(ob) if nb[k]["hash"] != ob[k]["hash"])

    def by_set(ids, bank):
        res = {}
        for i in ids:
            res.setdefault(sets.get(bank[i]["key"], "?"), []).append(i)
        return res

    def listed(groups):  # val (and unknown sets) are counted only, never listed
        return {s: (ids if s == "dev" else None) for s, ids in groups.items()}

    groups = {"added": by_set(added, nb), "removed": by_set(removed, ob), "modified": by_set(modified, nb)}
    papers = {"better": [], "worse": [], "mixed": []}
    paper_counts = {"better": {}, "worse": {}, "mixed": {}}
    for key in sorted(set(nr) & set(orr)):
        v = paper_verdict(orr[key], nr[key])
        if v == "same":
            continue
        s = sets.get(key, "?")
        paper_counts[v][s] = paper_counts[v].get(s, 0) + 1
        if s == "dev":
            papers[v].append({"key": key, "rel": nr[key].get("rel"), **{m: [orr[key].get(m), nr[key].get(m)] for m in ("error",) + WORSE_IF_UP + ("n",)}})
    return {
        "snapshot": cur.name, "previous": prev.name if prev else None,
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "snapshot_date": cur.run.get("date"), "commit": cur.commit, "previous_commit": prev.commit if prev else None,
        "integrity": cur.run.get("integrity"),
        "questions": {"added": len(added), "removed": len(removed), "modified": len(modified), "total": len(nb)},
        "questions_by_set": {k: {s: len(v) for s, v in g.items()} for k, g in groups.items()},
        "question_ids": {k: listed(g) for k, g in groups.items()},
        "papers_by_set": paper_counts, "papers": papers,
        "metrics": {"previous": totals(orr) if prev else None, "current": totals(nr)},
        "papers_only_in_previous": sorted(set(orr) - set(nr)), "papers_only_in_current": sorted(set(nr) - set(orr)),
    }


def report_md(r: dict) -> str:
    q, m = r["questions"], r["metrics"]
    L = [f"# Snapshot {r['snapshot']}", "",
         f"- 生成时间：{r['snapshot_date'] or '?'}（报告 {r['generated']}）",
         f"- 代码 commit：`{r['commit']}`；对比 {r['previous'] or '（无上一个快照）'} `{r['previous_commit'] or ''}`",
         f"- 运行完整性：{r['integrity']}", "",
         "## 题目变化（按 .bank.json 内容）", "",
         f"新增 {q['added']}，删除 {q['removed']}，修改 {q['modified']}，共 {q['total']} 题。", "",
         "| 集合 | 新增 | 删除 | 修改 |", "|---|---|---|---|"]
    sets = sorted(set().union(*[set(v) for v in r["questions_by_set"].values()]) or {"dev"})
    for s in sets:
        L.append(f"| {s} | " + " | ".join(str(r["questions_by_set"][k].get(s, 0)) for k in ("added", "removed", "modified")) + " |")
    L += ["", "val 与未知集合只计数，不列题目。", ""]
    for k, title in (("added", "新增"), ("removed", "删除"), ("modified", "修改")):
        ids = (r["question_ids"][k].get("dev") or [])
        if ids:
            L.append(f"<details><summary>dev {title} {len(ids)} 题</summary>\n")
            L += [f"- `{i}`" for i in ids]
            L.append("\n</details>\n")
    L += ["## 指标（.result.json）", "", "| 指标 | 上一个 | 本次 |", "|---|---|---|"]
    prev, cur = m["previous"] or {}, m["current"]
    for k in ("papers", "n", "marks", "review", "no_review_rate", "noMarks", "noSnapshot", "cropFlags", "other", "error_papers", "warning_papers"):
        L.append(f"| {k} | {prev.get(k, '—')} | {cur.get(k)} |")
    L += ["", "no_review_rate = 免复核率 = 1 − review / n（结果文件里没有正确率字段）。", "",
          "## 变好 / 变差的试卷", ""]
    for v, title in (("better", "变好"), ("worse", "变差"), ("mixed", "有升有降")):
        counts = r["papers_by_set"][v]
        L.append(f"**{title}**：" + ("，".join(f"{s} {c}" for s, c in sorted(counts.items())) or "0"))
        for p in r["papers"][v]:
            diffs = "，".join(f"{k} {v[0]}→{v[1]}" for k, v in p.items() if k not in ("key", "rel") and v[0] != v[1])
            L.append(f"- {p['rel']}（{diffs}）")
        L.append("")
    return "\n".join(L)


def summary_line(r: dict) -> str:
    q, m = r["questions"], r["metrics"]
    prev = (m["previous"] or {}).get("no_review_rate")
    cur = m["current"].get("no_review_rate")
    rate = f"免复核率 {prev}% → {cur}%" if prev is not None else f"免复核率 {cur}%"
    return f"+{q['added']} -{q['removed']} ~{q['modified']} 题, {rate}"


def do_compare(root: Path, latest: str | None) -> tuple[Snapshot, dict]:
    cur, prev = find_snapshot(root, latest)
    log(f"compare: {cur.name} vs {prev.name if prev else '(none)'}")
    r = compare(cur, prev)
    (cur.path / "_report.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    (cur.path / "_report.md").write_text(report_md(r), encoding="utf-8")
    log(f"  {summary_line(r)}  -> {cur.path / '_report.md'}")
    return cur, r


# ---------------------------------------------------------------- publish

def find_git() -> str:
    if os.environ.get("VCE_GIT"):
        return os.environ["VCE_GIT"]
    g = shutil.which("git")
    if g:
        return g
    hits = sorted(glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\GitHubDesktop\app-*\resources\app\git\cmd\git.exe")))
    if hits:
        return hits[-1]
    raise HousekeepingError("git not found (set VCE_GIT)")


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run([find_git(), "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise HousekeepingError(f"git {' '.join(args)} failed ({p.returncode}):\n{p.stdout}{p.stderr}")
    return p


def redact_bank(b: dict) -> dict:
    paper = {k: b.get("paper", {}).get(k) for k in SAFE_PAPER_FIELDS if k in (b.get("paper") or {})}
    qs = []
    for q in b.get("questions") or []:
        r = {k: q[k] for k in SAFE_QUESTION_FIELDS if k in q}
        r["text_sha256"] = hashlib.sha256(question_text(q).encode("utf-8")).hexdigest()
        r["sub_parts"] = [{"label": p.get("label"), "marks": p.get("marks"), "text_sha256": hashlib.sha256((p.get("text") or "").encode("utf-8")).hexdigest()} for p in (q.get("sub_parts") or [])]
        r["figures"] = len(q.get("figures") or [])
        r["math_problems"] = len(q.get("math_problems") or [])
        qs.append(r)
    assets = [{k: a.get(k) for k in ("id", "kind", "owner", "mime", "size", "file", "sha256") if k in a} for a in (b.get("assets") or [])]
    return {"paper": paper, "questions": qs, "assets": assets, "redacted": "question text replaced by text_sha256"}


def redact_result(r: dict) -> dict:
    r = dict(r)
    if "cover" in r:
        r["cover"] = bool(r["cover"])
    return r


GITIGNORE = "*.jpg\n*.jpeg\n*.png\n*.pdf\n"


def publish_one(root: Path, repo: Path, cur: Snapshot, report: dict, full_text: bool) -> None:
    for sub in ("bank", "results", "reports"):
        (repo / sub).mkdir(exist_ok=True)
    gi = repo / ".gitignore"
    if not gi.exists() or "*.png" not in gi.read_text(encoding="utf-8"):
        gi.write_text(GITIGNORE, encoding="utf-8")
    # overwrite in place (same file names each time) so git stores only the differences
    for sub, suffix in (("bank", ".bank.json"), ("results", ".result.json")):
        keep = set()
        for f in cur.files(suffix):
            data = json.loads(f.read_text(encoding="utf-8"))
            data = (data if full_text else redact_bank(data)) if sub == "bank" else redact_result(data)
            (repo / sub / f.name).write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            keep.add(f.name)
        for old in (repo / sub).glob(f"*{suffix}"):
            if old.name not in keep:
                old.unlink()
    (repo / "reports" / f"{cur.name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (repo / "reports" / f"{cur.name}.md").write_text(report_md(report), encoding="utf-8")
    line = f"- {dt.date.today().isoformat()} {cur.name} (`{cur.commit}`): {summary_line(report)}\n"
    cl = repo / "CHANGELOG.md"
    if not cl.exists():
        cl.write_text("# vce-bank snapshots\n\n", encoding="utf-8")
    with cl.open("a", encoding="utf-8") as fh:
        fh.write(line)
    # size guard before anything is committed
    big = [(f, f.stat().st_size) for f in repo.rglob("*") if f.is_file() and ".git" not in f.relative_to(repo).parts and f.stat().st_size > MAX_FILE_MB * 2 ** 20]
    if big:
        raise HousekeepingError("files over %d MB, not pushing: %s" % (MAX_FILE_MB, ", ".join(f"{f} ({s / 2 ** 20:.1f} MB)" for f, s in big)))
    git(repo, "add", "-A")
    msg = f"snapshot {cur.name}: {summary_line(report)}"
    if git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
        git(repo, "commit", "-q", "-m", msg)
    push = git(repo, "push", check=False)
    if push.returncode != 0:
        raise HousekeepingError(f"git push failed, nothing will be deleted:\n{push.stdout}{push.stderr}")
    with (root / ".published").open("a", encoding="utf-8") as fh:
        fh.write(cur.name + "\n")
    log(f"publish: {msg} -> pushed")


def check_data_repo(repo: Path) -> None:
    if not (repo / ".git").exists():
        raise HousekeepingError(
            f"data repository {repo} does not exist. Create a PRIVATE GitHub repository (e.g. vce-bank-data), then:\n"
            f"  git clone <its url> {repo}\n(this script never creates repositories on GitHub)")
    if not git(repo, "remote", check=False).stdout.strip():
        raise HousekeepingError(f"{repo} has no remote to push to")


def do_publish(root: Path, repo: Path, cur: Snapshot, report: dict, full_text: bool) -> None:
    if cur.run.get("integrity") not in (None, "ok"):
        raise HousekeepingError(f"{cur.name} integrity is {cur.run.get('integrity')!r}; not publishing")
    check_data_repo(repo)
    publish_one(root, repo, cur, report, full_text)


def do_backfill(root: Path, repo: Path, full_text: bool) -> None:
    check_data_repo(repo)
    published = set(read_lines(root / ".published"))
    snaps = [s for s in list_snapshots(root) if not s.running]
    last = None
    for i, s in enumerate(snaps):
        if s.name in published:
            continue
        r = compare(s, snaps[i - 1] if i else None)
        publish_one(root, repo, s, r, full_text)
        last = s
    newest = snaps[-1] if snaps else None
    if last and newest and last.name != newest.name:  # bank/ must end on the newest snapshot
        publish_one(root, repo, newest, compare(newest, snaps[-2] if len(snaps) > 1 else None), full_text)


# ---------------------------------------------------------------- prune

def dir_size(p: Path) -> int:
    total = 0
    for dirpath, _, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total


# Asset register (ATLAS III P1): <bank>/.assets.json says what each folder is. Prune never infers this from a
# folder name: a snapshot is deletable only if the register explicitly gives it a cleanable class.
CLEANABLE_CLASSES = {"temp_output", "regenerable_cache"}


def asset_register(root: Path) -> dict:
    f = root / ".assets.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("assets") or {}
    except Exception as e:
        raise HousekeepingError(f"cannot read asset register {f}: {e}")


def plan_prune(root: Path, keep_latest: int) -> tuple[list[Snapshot], list[tuple[Snapshot, str]]]:
    snaps = list_snapshots(root)
    register = asset_register(root)
    pinned = set(read_lines(root / ".keep"))
    published = set(read_lines(root / ".published"))
    now = time.time()
    newest = [s.name for s in sorted(snaps, key=lambda s: (s.time, s.name), reverse=True)[:keep_latest]]
    delete, kept = [], []
    for s in snaps:
        if s.name in newest:
            kept.append((s, f"newest {keep_latest}"))
        elif s.name in pinned:
            kept.append((s, "pinned in .keep"))
        elif s.running:
            kept.append((s, "running (_run.lock)"))
        elif now - s.last_touched() < MIN_AGE_HOURS * 3600:
            kept.append((s, f"changed within {MIN_AGE_HOURS:g} h"))
        elif s.name not in published:
            kept.append((s, "not published to GitHub"))
        elif (register.get(s.name) or {}).get("class") not in CLEANABLE_CLASSES:
            kept.append((s, f"asset class {(register.get(s.name) or {}).get('class') or 'unregistered'} is not cleanable"))
        else:
            delete.append(s)
    return delete, kept


def assert_deletable(root: Path, p: Path) -> None:
    rp, rr = p.resolve(), root.resolve()
    if not allowed_root(rr):
        raise HousekeepingError(f"refusing to delete under {rr}: only {DEFAULT_BANK_ROOT} is allowed")
    if os.path.normcase(str(rp.parent)) != os.path.normcase(str(rr)) or p.name.startswith(("_", ".")) or is_link(p) or not p.is_dir():
        raise HousekeepingError(f"refusing to delete {p}: not a snapshot folder directly inside {rr}")


def rmtree(p: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "rd", "/s", "/q", str(p)], capture_output=True)
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


def referenced_assets(root: Path, snaps: list[Snapshot]) -> set[str]:
    refs = set()
    for s in snaps:
        man = s.path / "_assets.manifest"
        for line in read_lines(man):
            refs.add(os.path.normcase(line.split("\t")[-1].replace("\\", "/").split("_assets/")[-1]))
        for f in s.files(".bank.json"):
            try:
                b = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for a in b.get("assets") or []:
                fn = str(a.get("file") or "").replace("\\", "/")
                if "_assets/" in fn:
                    refs.add(os.path.normcase(fn.split("_assets/")[-1]))
    return refs


def do_prune(root: Path, keep_latest: int, apply: bool, workers: int = 4) -> dict:
    if not allowed_root(root):
        raise HousekeepingError(f"refusing to prune {root}: only {DEFAULT_BANK_ROOT} is allowed")
    # evidence-integrity freeze (ATLAS III P0): while <bank>/.deletion-frozen exists nothing is deleted, --apply or not
    if apply and (root / ".deletion-frozen").exists():
        log(f"prune: deletion is frozen ({root / '.deletion-frozen'} exists); falling back to a dry run")
        apply = False
    delete, kept = plan_prune(root, keep_latest)
    mode = "DELETE" if apply else "DRY-RUN (nothing deleted)"
    log(f"prune [{mode}] keep newest {keep_latest} under {root}")
    for s, why in kept:
        log(f"  keep    {s.name:<12} {why}")
    sizes = {}
    for s in delete:
        assert_deletable(root, s.path)
        sizes[s.name] = dir_size(s.path)
        log(f"  delete  {s.name:<12} {sizes[s.name] / 2 ** 30:6.2f} GB")
    if apply and delete:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(lambda s: rmtree(s.path), delete))
    # shared image cache: files no remaining snapshot references
    assets_dir = root / "_assets"
    asset_bytes, asset_files = 0, 0
    orphans_cleanable = bool((asset_register(root).get("_assets") or {}).get("orphan_delete"))
    if apply and not orphans_cleanable:
        log("  _assets: orphan deletion not enabled in .assets.json; reporting only")
    if assets_dir.is_dir() and not is_link(assets_dir):
        remaining = [s for s in list_snapshots(root) if s.name not in {d.name for d in delete}] if not apply else list_snapshots(root)
        refs = referenced_assets(root, remaining)
        now = time.time()
        for f in assets_dir.rglob("*"):
            if not f.is_file():
                continue
            rel = os.path.normcase(f.relative_to(assets_dir).as_posix())
            if rel in refs or now - f.stat().st_mtime < MIN_AGE_HOURS * 3600:
                continue
            asset_bytes += f.stat().st_size
            asset_files += 1
            if apply and orphans_cleanable:
                f.unlink()
    freed = sum(sizes.values()) + asset_bytes
    log(f"  _assets: {asset_files} unreferenced files, {asset_bytes / 2 ** 30:.2f} GB")
    log(f"  {'freed' if apply else 'would free'} {freed / 2 ** 30:.2f} GB ({len(delete)} snapshots)")
    return {"delete": [s.name for s in delete], "kept": {s.name: why for s, why in kept}, "bytes": freed, "applied": apply}


# ---------------------------------------------------------------- disk

def disk_check(root: Path, for_new_run: bool = False) -> int:
    free_gb = shutil.disk_usage(root).free / 2 ** 30
    if free_gb < WARN_FREE_GB:
        bar = "!" * 70
        log(f"{bar}\n!! LOW DISK: {free_gb:.1f} GB free on {root.anchor} (warning below {WARN_FREE_GB:g} GB)\n{bar}")
    else:
        log(f"disk: {free_gb:.1f} GB free on {root.anchor}")
    if for_new_run and free_gb < REFUSE_FREE_GB:
        log(f"REFUSING a new snapshot: less than {REFUSE_FREE_GB:g} GB free")
        return 4
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "compare", "publish", "prune", "disk-check"])
    ap.add_argument("--bank-root", default=str(DEFAULT_BANK_ROOT))
    ap.add_argument("--data-repo", default=None)
    ap.add_argument("--latest", default=None, help="snapshot folder name (default: newest finished)")
    ap.add_argument("--keep", type=int, default=None, help=f"KEEP_LATEST (default {KEEP_LATEST}, or keep_latest in .housekeeping.json)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="print what would be deleted (default unless prune_apply is set)")
    g.add_argument("--apply", action="store_true", help="really delete")
    ap.add_argument("--backfill", action="store_true", help="publish: every unpublished snapshot, oldest first")
    ap.add_argument("--for-new-run", action="store_true", help="disk-check: exit 4 below the refuse threshold")
    a = ap.parse_args(argv)
    root = Path(a.bank_root)
    try:
        cfg = load_config(root)
        keep = a.keep if a.keep is not None else int(cfg.get("keep_latest", KEEP_LATEST))
        if keep < 1:
            raise HousekeepingError("KEEP_LATEST must be at least 1")
        repo = Path(a.data_repo or cfg.get("data_repo") or DEFAULT_DATA_REPO)
        full_text = bool(cfg.get("publish_full_text", False))
        apply = a.apply or (bool(cfg.get("prune_apply", False)) and not a.dry_run)
        if a.command == "disk-check":
            return disk_check(root, a.for_new_run)
        if a.command in ("run", "publish", "prune") and not allowed_root(root):
            raise HousekeepingError(f"{root} is not the snapshot bank {DEFAULT_BANK_ROOT}; only compare works elsewhere")
        if a.command == "compare":
            do_compare(root, a.latest)
            return 0
        if a.command == "publish":
            if a.backfill:
                do_backfill(root, repo, full_text)
            else:
                cur, r = do_compare(root, a.latest)
                do_publish(root, repo, cur, r, full_text)
            return 0
        if a.command == "prune":
            do_prune(root, keep, apply)
            return 0
        # run
        disk_check(root)
        cur, r = do_compare(root, a.latest)
        try:
            do_publish(root, repo, cur, r, full_text)
        except HousekeepingError as e:
            log(f"publish failed, prune skipped:\n{e}")
            return 1
        do_prune(root, keep, apply)
        return 0
    except HousekeepingError as e:
        log(f"ERROR: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
