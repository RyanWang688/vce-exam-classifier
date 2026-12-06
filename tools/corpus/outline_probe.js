// Debug helper (dev only, round 58 census): what a page holds where formulas are drawn as filled outlines.
// await __outlineDump(page, y0, y1) -> { glyphs (text layer), outlines (bbox, size), matched (outlineAtoms result) }
window.__outlineDump = async (number, y0 = 0, y1 = 9999) => {
  const pdf = await ensurePdf();
  const page = await pdf.getPage(number);
  const viewport = turnedViewport(page, 1);
  const layout = await readPageLayout(page, viewport);
  await resolveGlyphs(layout.glyphs);
  const r = (v) => Math.round(v * 10) / 10;
  const band = (top, bottom) => bottom >= y0 && top <= y1;
  const glyphs = layout.glyphs.filter((a) => (a.ch || '').trim() && band(a.y - a.size, a.y));
  const outlines = (layout.outlines || []).filter((o) => band(o.y0, o.y1));
  const atoms = glyphs.map(makeAtom);
  const matched = outlineAtoms(outlines, atoms, []);
  return {
    totalOutlines: (layout.outlines || []).length,
    glyphs: glyphs.map((a) => [a.ch, r(a.x0), r(a.y), r(a.size), (a.fontName || '').replace(/^.*\+/, '').slice(0, 16)]).join(' | '),
    outlines: outlines.slice(0, 80).map((o) => [r(o.x0), r(o.x1), r(o.y0), r(o.y1)].join(',')).join(' | '),
    matched: matched.map((a) => [a.ch, r(a.x0), r(a.y)].join(',')).join(' | '),
  };
};
