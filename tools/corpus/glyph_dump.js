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
