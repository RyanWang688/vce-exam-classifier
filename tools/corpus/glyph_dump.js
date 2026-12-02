// Debug helper (dev only): dump the raw glyphs (baseline y, size) around big operators on one page of the open paper.
// await __glyphDump(page, { near: '∫', radius: 30 }) -> rows of [ch, x0, x1, y, size] rounded, sorted by y then x.
window.__glyphDump = async (number, { near = '∫', radius = 30 } = {}) => {
  const pdf = await ensurePdf();
  const page = await pdf.getPage(number);
  const viewport = turnedViewport(page, 1);
  const layout = await readPageLayout(page, viewport);
  await resolveGlyphs(layout.glyphs);
  const g = layout.glyphs.filter((a) => (a.ch || '').trim());
  const ops = g.filter((a) => a.ch === near);
  const keep = g.filter((a) => ops.some((o) => Math.abs(a.y - o.y) <= radius && a.x0 >= o.x0 - radius && a.x1 <= o.x1 + radius * 1.5));
  const r = (v) => Math.round(v * 10) / 10;
  return keep.sort((a, b) => a.y - b.y || a.x0 - b.x0).map((a) => [a.ch, r(a.x0), r(a.x1), r(a.y), r(a.size || 0)]);
};

// All primitives in a horizontal band of a page (ADR-002 debugging): glyphs with font, drawn rules, radical marks,
// bars, brackets and strokes. await __primDump(page, y0, y1) -> { glyphs, rules, radicals, bars, brackets, strokes }
window.__primDump = async (number, y0, y1) => {
  const pdf = await ensurePdf();
  const page = await pdf.getPage(number);
  const viewport = turnedViewport(page, 1);
  const layout = await readPageLayout(page, viewport);
  await resolveGlyphs(layout.glyphs);
  const r = (v) => Math.round(v * 10) / 10;
  const inBand = (top, bottom) => bottom >= y0 && top <= y1;
  return {
    glyphs: layout.glyphs.filter((a) => (a.ch || '').trim() && inBand(a.y - a.size, a.y)).sort((a, b) => a.y - b.y || a.x0 - b.x0)
      .map((a) => [a.ch, r(a.x0), r(a.x1), r(a.y), r(a.size || 0), (a.fontName || '').replace(/^.*\+/, '').slice(0, 18)]),
    rules: layout.rules.filter((x) => inBand(x.y0, x.y1)).map((x) => [r(x.x0), r(x.x1), r(x.y0), r(x.y1)]),
    radicals: layout.radicals.filter((x) => inBand(x.y0, x.bottom)).map((x) => [r(x.x0), r(x.ruleX0), r(x.x1), r(x.y0), r(x.bottom)]),
    bars: layout.bars.filter((x) => inBand(x.y0, x.y1)).map((x) => [r(x.x0), r(x.x1), r(x.y0), r(x.y1)]),
    brackets: (layout.brackets || []).filter((x) => inBand(x.y0, x.y1)).map((x) => [x.ch, r(x.x0), r(x.x1), r(x.y0), r(x.y1)]),
    strokes: (layout.strokes || []).filter((x) => inBand(x.top, x.bottom)).map((x) => [x.ch, r(x.x0), r(x.x1), r(x.top), r(x.bottom)]),
    diagonals: (layout.diagonals || []).filter((x) => inBand(x.y0, x.y1)).map((x) => [r(x.x0), r(x.x1), r(x.y0), r(x.y1), x.risesRight]),
  };
};

// Inventory of glyphs that end as U+FFFD (round 49, glyph recovery; dev papers only). For every distinct
// (font, glyph) that resolveGlyphs leaves unrecognised: font, raw label, size, its signature, the characters
// before / after it on the same line, and the nearest shapes among candidates rendered from an installed font.
// await __unknownGlyphs({ font: 'Cambria Math', candidates: '...' }) -> [{ font, raw, size, pages, ctx, sig, top3 }]
window.__unknownGlyphs = async ({ font = 'Cambria Math', candidates = '' } = {}) => {
  const pdf = await ensurePdf();
  const refs = [];
  for (const ch of [...candidates]) { const s = glyphSignature(font, ch); if (s) refs.push({ ch, ...s }); }
  const hex = (bits) => bits.join('').match(/.{4}/g).map((b) => parseInt(b, 2).toString(16)).join('');
  const seen = new Map();
  for (let n = 1; n <= pdf.numPages; n++) {
    const page = await pdf.getPage(n);
    const layout = await readPageLayout(page, turnedViewport(page, 1));
    const raw = layout.glyphs.map((g) => g.unicode);
    await resolveGlyphs(layout.glyphs);
    const glyphs = layout.glyphs;
    glyphs.forEach((g, i) => {
      if (g.ch !== UNKNOWN_GLYPH) return;
      const key = `${g.fontName}|${raw[i]}|${g.fontChar}|${Math.round(g.size)}`;
      const line = glyphs.filter((o) => Math.abs(o.y - g.y) < g.size * 0.6).sort((a, b) => a.x0 - b.x0);
      const at = line.indexOf(g);
      const ctx = line.slice(Math.max(0, at - 6), at).map((o) => o.ch).join('') + '[?]' + line.slice(at + 1, at + 7).map((o) => o.ch).join('');
      if (seen.has(key)) { const e = seen.get(key); e.count++; if (!e.pages.includes(n)) e.pages.push(n); return; }
      const s = glyphSignature(g.font, g.fontChar);
      const score = (ref) => { let d = 0; for (let k = 0; k < 144; k++) if (ref.bits[k] !== s.bits[k]) d++; return d / 144; };
      const top3 = s ? refs.map((ref) => [ref.ch, +score(ref).toFixed(3), +(Math.abs(ref.top - s.top) + Math.abs(ref.bottom - s.bottom) + Math.abs(ref.width - s.width)).toFixed(2)])
        .sort((a, b) => a[1] - b[1]).slice(0, 3) : [];
      seen.set(key, { font: (g.fontName || '').replace(/^.*\+/, ''), raw: raw[i], size: Math.round(g.size * 10) / 10, count: 1, pages: [n], ctx,
        sig: s ? [hex(s.bits), +s.top.toFixed(2), +s.bottom.toFixed(2), +s.left.toFixed(2), +s.width.toFixed(2)] : null, top3 });
    });
  }
  return [...seen.values()];
};
