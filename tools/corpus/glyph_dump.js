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
