// P6 tag probe (protocol docs/eval/P6_DEV_RISK_QUEUE_PROTOCOL.md §3). Replace __RELS__ with a JSON array of rels or [rel, path] pairs (newcorpus papers load as ../newcorpus/<rel>); run via order-probe.mjs --eval.
(async () => {
  const rels = __RELS__;
  const out = {};
  for (const entry of rels) {
    const [rel, path] = Array.isArray(entry) ? entry : [entry, entry];
    try { await __try(path); } catch (e) { out[rel] = { err: String(e) }; continue; }
    const H = {};
    const pages = [];
    try { if (state.pdf) for (let i = 1; i <= state.pdf.numPages; i++) { const v = (await state.pdf.getPage(i)).getViewport({ scale: 1 }); H[i] = v.height; } } catch (e) {}
    const dropped = {};
    const routes = {};
    try {
      ATLAS.pages.forEach((page) => {
        routes[page.number] = page.route;
        atlasFates(page).forEach(({ node, fate }) => {
          if (fate === 'dropped' && ATLAS_CONTENT.has(node.kind)) (dropped[page.number] = dropped[page.number] || []).push([node.y0, node.y1, node.kind]);
        });
      });
    } catch (e) {}
    out[rel] = { routes, qs: state.questions.map((q) => {
      const regs = q.crop_regions || [];
      let drop = 0;
      regs.forEach((g) => { const h = H[g.page]; (dropped[g.page] || []).forEach(([y0, y1]) => { if (h && y0 >= g.topRatio * h && y1 <= (g.cutBottom || 1) * h) drop += 1; }); });
      return { sec: q.section || '', n: String(q.question_number), page: q.page, regs, figs: (q.figures || []).length, drop,
        text: [q.text, ...(q.sub_parts || []).map((p) => `[${p.label}] ${p.text}`)].join('\n') };
    }) };
  }
  return JSON.stringify(out);
})()
