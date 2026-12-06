// Debug helper (dev only): count glyph labels per font family over all pages of the open paper.
// await __fontCensus(/^MM/) -> { fontName: { label: count } }; the label is the resolved character.
window.__fontCensus = async (fontRe = /./, pages = null) => {
  const pdf = await ensurePdf();
  const out = {};
  for (let n = 1; n <= pdf.numPages; n++) {
    if (pages && !pages.includes(n)) continue;
    const page = await pdf.getPage(n);
    const layout = await readPageLayout(page, turnedViewport(page, 1));
    await resolveGlyphs(layout.glyphs);
    for (const g of layout.glyphs) {
      const f = (g.fontName || '').replace(/^.*\+/, '');
      if (!fontRe.test(f)) continue;
      const k = `${g.clean ?? ''}→${g.ch ?? ''}`;
      (out[f] ||= {})[k] = (out[f][k] || 0) + 1;
    }
  }
  return out;
};

// For each distinct (font, label) in fonts matching fontRe: what the shape matcher reads (strict, relaxed, top candidates).
window.__fontShapes = async (fontRe = /./) => {
  const pdf = await ensurePdf();
  const seen = new Map();
  for (let n = 1; n <= pdf.numPages; n++) {
    const page = await pdf.getPage(n);
    const layout = await readPageLayout(page, turnedViewport(page, 1));
    await resolveGlyphs(layout.glyphs);
    for (const g of layout.glyphs) {
      const f = (g.fontName || '').replace(/^.*\+/, '');
      if (!fontRe.test(f)) continue;
      const k = `${f} ${g.clean}`;
      if (seen.has(k)) { seen.get(k).n++; continue; }
      try { await document.fonts.load(`96px "${g.font}"`, g.fontChar); } catch (e) { /* */ }
      const sig = glyphSignature(g.font, g.fontChar);
      const info = {}, info2 = {};
      const strict = sig ? matchGlyph(sig, GLYPH_REFS, false, '', info) : null;
      const relaxed = sig ? matchGlyph(sig, GLYPH_REFS, true, '', info2) : null;
      seen.set(k, { n: 1, page: n, strict, relaxed, top: (info2.top || info.top || []).slice(0, 3).map((c) => Array.isArray(c) ? [c[0], Math.round(c[1] * 1000) / 1000] : c),
        h: sig ? Math.round((sig.top + sig.bottom) * 100) / 100 : null });
    }
  }
  return Object.fromEntries(seen);
};
