"""FONTKEY: treat a PDF font's glyph->character mapping as an unknown substitution key and recover it.

Research prototype (AEGIS checkpoint 7). It never reads exam text from the repo; every input and output with
exam text lives outside the repository (see docs/eval/OPERATION_TITAN_ATLAS_IV_AEGIS_REPORT.md, checkpoint 7).

Why: a large share of silent "garbled" errors come from the source text layer itself (missing or lying
ToUnicode / custom encodings). Every downstream check that trusts the text layer is blind to them. But a font
inside one document is a consistent substitution cipher: the same glyph code is always the same character.
So the key can be inferred from three kinds of evidence, all taken from the document itself:

  * global consistency: one character per glyph code across every occurrence in the document;
  * glyph metrics: the advance width the PDF itself stores for each glyph (visual evidence, not a guess);
  * context: a character n-gram model trained only on trusted text from Dev papers outside the test fold.

Each recovered glyph carries a margin (log-likelihood gap to the best alternative). Below the frozen margin it
abstains and keeps the glyph unknown. A glyph is never invented: only glyphs that exist in the source are decoded.

Input records are produced by `dump` (pdfminer): (page, fontname, cid, text, x0, x1, y0, y1, size, upright).
"""
from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict

SPACE = ' '


def is_bad(text: str) -> bool:
    """Glyph text that is not usable evidence: unmapped CID, private use, replacement char, control chars."""
    if not text or text.startswith('(cid:'):
        return True
    for ch in text:
        o = ord(ch)
        if 0xE000 <= o <= 0xF8FF or o == 0xFFFD or (o < 0x20 and ch not in '\t'):
            return True
    return False


def norm_text(text: str) -> str:
    if text in ('\t', ' ', ' ', ' ', ' '):
        return SPACE
    return text


def family(fontname: str) -> str:
    """Font program family with the subset tag removed (ABCDEF+TimesNewRomanPSMT -> TimesNewRomanPSMT)."""
    return re.sub(r'^[A-Z]{6}\+', '', fontname or '')


def build_lines(recs):
    """Group glyph records into lines (pdfminer emits them in reading order). Returns lists of glyph dicts;
    a geometric gap wider than 0.2 em becomes an inserted fixed space token (font None)."""
    lines, cur, prev = [], [], None
    for r in recs:
        page, font, cid, text, x0, x1, y0, y1, size, upright = r
        if not upright or size <= 0:
            continue
        g = {'page': page, 'font': font, 'cid': cid, 'text': text, 'x0': x0, 'x1': x1, 'y0': y0, 'size': size}
        if prev is not None:
            same = page == prev['page'] and abs(y0 - prev['y0']) < 0.5 * max(size, prev['size']) and x0 > prev['x0'] - 0.5
            if not same:
                if cur:
                    lines.append(cur)
                cur = []
            elif x0 - prev['x1'] > 0.2 * max(size, prev['size']):
                cur.append({'font': None, 'cid': None, 'text': SPACE, 'x0': prev['x1'], 'x1': x0, 'size': size})
        cur.append(g)
        prev = g
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- character language model (Witten-Bell)
class CharLM:
    def __init__(self, order=5):
        self.order = order
        self.counts = [defaultdict(Counter) for _ in range(order)]
        self.vocab = Counter()
        self.cache = {}

    def train_line(self, s: str):
        s = '\x02' * (self.order - 1) + s + '\x03'
        for i in range(self.order - 1, len(s)):
            ch = s[i]
            self.vocab[ch] += 1
            for k in range(self.order):
                self.counts[k][s[i - k:i]][ch] += 1

    def finish(self):
        self.V = len(self.vocab) + 1
        self.tot = [{c: (sum(v.values()), len(v)) for c, v in lvl.items()} for lvl in self.counts]

    def logp(self, ctx: str, ch: str) -> float:
        key = (ctx, ch)
        v = self.cache.get(key)
        if v is not None:
            return v
        p = 1.0 / self.V
        for k in range(self.order):
            c = ctx[len(ctx) - k:] if k else ''
            t = self.tot[k].get(c)
            if not t:
                break
            n, types = t
            lam = n / (n + types)
            p = lam * self.counts[k][c][ch] / n + (1 - lam) * p
        v = math.log(p)
        if len(self.cache) < 4_000_000:
            self.cache[key] = v
        return v

    def score(self, s: str, start=0, end=None, pad=True) -> float:
        """Sum of log p for characters s[start:end] given everything before them."""
        if pad:
            s = '\x02' * (self.order - 1) + s + '\x03'
            start += self.order - 1
            end = len(s) if end is None else end + self.order - 1
        total = 0.0
        for i in range(start, end):
            total += self.logp(s[max(0, i - self.order + 1):i], s[i])
        return total


# ---------------------------------------------------------------- glyph advance-width evidence
class WidthModel:
    """Normalised advance width (x1-x0)/size per (family, text), learned from trusted fonts only."""

    def __init__(self):
        self.fam = defaultdict(lambda: defaultdict(list))
        self.pool = defaultdict(list)

    def add(self, fontname, text, w):
        self.fam[family(fontname)][text].append(w)
        self.pool[text].append(w)

    def finish(self):
        def stat(v):
            v = sorted(v)
            m = v[len(v) // 2]
            mad = sorted(abs(x - m) for x in v)[len(v) // 2]
            return m, max(0.012, 1.4826 * mad), len(v)
        self.fs = {f: {t: stat(v) for t, v in d.items() if len(v) >= 3} for f, d in self.fam.items()}
        self.ps = {t: stat(v) for t, v in self.pool.items() if len(v) >= 3}

    def ll(self, fontname, text, w) -> float:
        """Log-likelihood of an observed width under character `text`, robust (Student-like tail)."""
        f = self.fs.get(family(fontname), {})
        if text in f:
            m, s, _ = f[text]
            s = max(s, 0.012)
        elif text in self.ps:
            m, s, _ = self.ps[text]
            s = max(s, 0.04)  # other families: weak evidence
        else:
            return -6.0
        z = (w - m) / s
        return max(-12.0, -0.5 * z * z)


# ---------------------------------------------------------------- solver
class Solver:
    def __init__(self, lm: CharLM, wm: WidthModel, alphabet, width_weight=3.0, seed=0):
        self.lm, self.wm, self.alphabet = lm, wm, list(alphabet)
        self.ww = width_weight
        self.rng = random.Random(seed)

    def _ev(self, v, c):
        """Glyph-level visual evidence for v = c: advance width plus (when available) pixel match."""
        # every occurrence is a separate rendering of the glyph, so pixel evidence accumulates like context does
        px = self.shape.get(v, {}).get(c, self.shape_default.get(v, 0.0))
        return self.ww * self.wm.ll(v[0], c, self.wobs[v]) + px * math.sqrt(len(self.occ[v]))

    def solve(self, lines, cipher_fonts, sweeps=6, sample=30, restarts=2, shape=None, shape_default=None):
        """lines: output of build_lines. Glyphs whose font is in cipher_fonts are unknowns keyed by (font, cid).
        Every other glyph keeps its own (trusted) text. Returns {var: (char, margin, count, candidates)}."""
        occ = defaultdict(list)  # var -> [(line index, token index)]
        widths = defaultdict(list)
        for li, line in enumerate(lines):
            for ti, g in enumerate(line):
                if g['font'] in cipher_fonts:
                    v = (g['font'], g['cid'] if g['cid'] is not None else g['text'])
                    occ[v].append((li, ti))
                    widths[v].append((g['x1'] - g['x0']) / g['size'])
        if not occ:
            return {}
        self.lines = lines
        self.occ = occ
        self.shape, self.shape_default = shape or {}, shape_default or {}
        self.wobs = {v: sorted(w)[len(w) // 2] for v, w in widths.items()}
        variables = sorted(occ, key=lambda v: -len(occ[v]))
        self.by_line, self._samples = {}, {}
        for v in variables:
            d = defaultdict(list)
            for li, ti in occ[v]:
                d[li].append(ti)
            self.by_line[v] = d
        best_key, best_total = None, -1e18
        for r in range(restarts):
            key = self._init_key(variables, jitter=r > 0)
            for _ in range(sweeps):
                changed = 0
                order = variables[:]
                if r:
                    self.rng.shuffle(order)
                for v in order:
                    cands = self._rank(v, key, sample)
                    if cands[0][1] != key[v]:
                        self._apply(key, v, cands[0][1])
                        changed += 1
                if not changed:
                    break
            total = self._total(key, variables)
            if total > best_total:
                best_total, best_key = total, dict(key)
        out = {}
        for v in variables:
            cands = self._rank(v, best_key, sample=400)
            (s1, c1), (s2, c2) = cands[0], cands[1]
            out[v] = {'char': c1, 'margin': s1 - s2, 'count': len(occ[v]), 'alt': c2,
                      'width_ll': self.wm.ll(v[0], c1, self.wobs[v]), 'shape_term': self.shape.get(v, {}).get(c1),
                      'cands': [(round(g - s1, 2), c) for g, c in cands[:12]]}
        return out

    # One glyph per character inside one font (subset fonts never carry two glyphs for one character), so a move
    # that gives v a character already held by u in the same font is a swap: u takes v's old character.
    def _holder(self, key, v, c):
        for u, cu in key.items():
            if u != v and u[0] == v[0] and cu == c:
                return u
        return None

    def _apply(self, key, v, c):
        u = self._holder(key, v, c)
        if u is not None:
            key[u] = key[v]
        key[v] = c

    def _init_key(self, variables, jitter=False):
        key, used = {}, defaultdict(set)
        uni = {c: self.lm.logp('', c) for c in self.alphabet}
        for v in variables:
            scored = sorted(((self._ev(v, c) + uni[c] + (self.rng.random() * 3 if jitter else 0), c)
                             for c in self.alphabet if c not in used[v[0]]), reverse=True)
            key[v] = scored[0][1]
            used[v[0]].add(key[v])
        return key

    def _line_string(self, line, key, override=None):
        parts = []
        for g in line:
            if g['font'] is None:
                parts.append(SPACE)
                continue
            v = (g['font'], g['cid'] if g['cid'] is not None else g['text'])
            if override and v == override[0]:
                parts.append(override[1])
            elif v in key:
                parts.append(key[v])
            else:
                parts.append(norm_text(g['text']) if not is_bad(g['text']) else '\x01')
        return parts

    def _local(self, line_idx, positions, key, override):
        parts = self._line_string(self.lines[line_idx], key, override)
        n = self.lm.order - 1
        s = '\x02' * n + ''.join(parts) + '\x03'
        offs, o = [], n
        for p in parts:
            offs.append(o)
            o += len(p)
        total, seen, logp = 0.0, set(), self.lm.logp
        for ti in positions:
            a = offs[ti]
            b = min(len(s), a + len(parts[ti]) + n)
            for i in range(a, b):
                if i not in seen:
                    seen.add(i)
                    total += logp(s[i - n:i], s[i])
        return total

    def _sampled(self, v, sample):
        k = (v, sample)
        if k not in self._samples:
            ids = list(self.by_line[v])
            if len(ids) > sample:
                ids = random.Random(hash(str(v)) & 0xffff).sample(ids, sample)
            self._samples[k] = (ids, len(self.by_line[v]) / max(1, len(ids)))
        return self._samples[k]

    def _ctx(self, v, key, ids, scale):
        return sum(self._local(li, self.by_line[v][li], key, None) for li in ids) * scale

    def _rank(self, v, key, sample):
        """Score every character for v, with the swap it implies. Returns [(objective, char)] best first; the
        objective is the change in log-likelihood relative to the current key (context + width, v and the swapped u)."""
        ids_v, sc_v = self._sampled(v, sample)
        base_v = self._ctx(v, key, ids_v, sc_v) + self._ev(v, key[v])
        res = []
        for c in self.alphabet:
            u = self._holder(key, v, c) if c != key[v] else None
            k2 = key if c == key[v] else dict(key)
            if c != key[v]:
                if u is not None:
                    k2[u] = key[v]
                k2[v] = c
            gain = self._ctx(v, k2, ids_v, sc_v) + self._ev(v, c) - base_v
            if u is not None:
                ids_u, sc_u = self._sampled(u, sample)
                gain += (self._ctx(u, k2, ids_u, sc_u) + self._ev(u, k2[u])
                         - self._ctx(u, key, ids_u, sc_u) - self._ev(u, key[u]))
            res.append((gain, c))
        res.sort(reverse=True)
        return res

    def _total(self, key, variables):
        lines = {li for v in variables for li, _ in self.occ[v]}
        t = sum(self.lm.score(''.join(self._line_string(self.lines[li], key))) for li in lines)
        return t + sum(self._ev(v, key[v]) for v in variables)


def shape_terms(evidence, alphabet, alpha=25.0, noref=0.15, cap=20.0):
    """Turn pixel distances into log-likelihood terms. evidence: {v: {char: (distance, same_style)}}.
    A glyph box without ink can only be a space; a glyph with ink can never be one. A character with a trusted
    reference is scored by how much worse it matches than the best reference; a character without any reference
    in the document gets a fixed small penalty (no pixel evidence for or against it)."""
    terms, default = {}, {}
    for v, ev in evidence.items():
        if '__blank__' in ev:
            terms[v] = {c: (0.0 if c == SPACE else -cap) for c in alphabet}
            default[v] = -cap
            continue
        if not ev:
            continue
        dmin = min(d for d, _ in ev.values())
        t = {c: -min(cap, alpha * (d - dmin)) for c, (d, _) in ev.items()}
        t[SPACE] = -cap
        terms[v] = t
        default[v] = -min(cap, alpha * noref)
    return terms, default
