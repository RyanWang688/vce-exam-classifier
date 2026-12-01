// R1 experiment (round 46, dev only): does the OCR formula rebuild ("rich" rows) introduce digit / symbol errors that
// Tesseract's plain words do not have? Ground truth = the page's own native text layer (pages where it is reliable).
// Load in the app page after a dev paper is open (state.sourceFile set), then: await __ocrRouteExperiment([pages])
// Returns per page: digits / alphanumeric edit distance of plain and rich OCR rows against the native rows, and the
// characters each OCR variant produced that never occur in the native text (introduced symbols). Numbers only.
window.__ocrRouteExperiment = async (pageNumbers) => {
  const pdf = await ensurePdf();
  const norm = (rows) => rows.map((r) => latexToPlain(r.text || '')).join('\n');
  const digits = (s) => (s.match(/\d/g) || []).join('');
  const alnum = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
  const lev = (a, b) => {
    if (a.length > 6000 || b.length > 6000) { a = a.slice(0, 6000); b = b.slice(0, 6000); }
    let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = cur;
    }
    return prev[b.length];
  };
  if (!ocrWorker) ocrWorker = await window.Tesseract.createWorker('eng');
  const out = [];
  for (const number of pageNumbers) {
    const page = await pdf.getPage(number);
    const viewport = turnedViewport(page, 1);
    const layout = await readPageLayout(page, viewport);
    await resolveGlyphs(layout.glyphs);
    const native = norm(layoutRows(layout, viewport, number));
    const cells = await ocrPageCells(number, viewport);
    const plain = norm(rowsFromCells(cells, viewport, number));
    const rich = ocrLayouts.has(number) ? norm(ocrRows(number, viewport)) : null;
    const nd = digits(native);
    const na = alnum(native);
    const nativeChars = new Set(native);
    const introduced = (s) => [...new Set([...s].filter((c) => !nativeChars.has(c) && /[^\s\w]/.test(c)))].join('');
    // order-independent digit error: fractions / superscripts change reading order without changing the content
    const bag = (s) => { const c = {}; for (const d of digits(s)) c[d] = (c[d] || 0) + 1; return c; };
    const bagErr = (s) => { const a = bag(s), b = bag(native); let e = 0; for (const d of '0123456789') e += Math.abs((a[d] || 0) - (b[d] || 0)); return nd.length ? +(e / nd.length).toFixed(4) : null; };
    // high-resolution plain OCR (about 290 dpi instead of 190)
    let hiText = null;
    if (window.__ocrHiRes) {
      const hv = page.getViewport({ scale: 1.5 * (2200 / Math.max(viewport.width, viewport.height)) });
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(hv.width); canvas.height = Math.round(hv.height);
      await page.render({ canvasContext: canvas.getContext('2d'), viewport: hv, intent: 'print' }).promise;
      hiText = (await ocrWorker.recognize(canvas)).data.text;
    }
    const score = (s) => s === null ? null : {
      digit_bag_err: bagErr(s),
      digit_err: nd.length ? +(lev(digits(s), nd) / nd.length).toFixed(4) : null,
      alnum_cer: na.length ? +(lev(alnum(s), na) / na.length).toFixed(4) : null,
      introduced_symbols: introduced(s),
    };
    out.push({ page: number, native_digits: nd.length, native_alnum: na.length, plain: score(plain), rich: score(rich), plain_hires: score(hiText),
      chosen_by_pipeline: rich === null ? 'plain' : null });
  }
  return out;
};
