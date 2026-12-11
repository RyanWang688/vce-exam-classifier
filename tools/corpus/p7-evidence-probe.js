// P7 evidence-slice probe (docs/eval/P7_EVIDENCE_SLICE.md). Read-only: it wraps atlasL3Compare only to copy the
// L3 shadow units before the page drops them; no rule, threshold or output changes. Replace __ITEMS__ with a JSON
// array of [rel, path] pairs (newcorpus papers load as ../newcorpus/<rel>); run via order-probe.mjs --eval.
// Per question it returns the pipeline output plus the ATLAS evidence inside the question's crop regions:
// L0 source nodes with their fate, L0-2 glyph candidates, L1 role differences and orphan lines, L2 attachment
// differences, and L3 structure units with their decision and their comparison against the production output.
// Boxes are PDF points at scale 1 (y down); the assembler converts them to page fractions.
(async () => {
  const items = __ITEMS__;
  const out = {};
  if (!window.__p7wrapped) {
    const orig = window.atlasL3Compare;
    if (typeof orig !== 'function') return JSON.stringify({ err: 'atlasL3Compare is not a global function' });
    window.atlasL3Compare = function (page) {
      const L = page && page.l3;
      const snap = L ? L.units.map((u) => ({ u, inTable: Boolean(u.node && L.tableIds && u.node.ids.some((id) => L.tableIds.has(id))) })) : null;
      const result = orig.apply(this, arguments);
      if (snap) {
        const diffs = (page.l3stats && page.l3stats.diffs) || [];
        const truncated = diffs.length >= 300;
        page.__l3units = snap.map(({ u, inTable }) => {
          const n = u.node;
          const d = n ? diffs.find((x) => x.trace && x.trace === u.trace) : null;
          const rel = (u.scripts || []).map((s) => {
            const hit = diffs.find((x) => x.type === 'script-rel' && (x.ids || []).length && (x.ids || []).every((id) => s.child.ids.includes(id)));
            return { role: s.role, child_ids: s.child.ids, rival: s.rival ? { role: s.rival.role || null } : null, vs_production: hit ? hit.kind : truncated ? 'unknown' : 'agree' };
          });
          return {
            type: u.type, decision: u.decision, reason: u.reason || null, tex: u.tex || null, core_tex: u.coreTex || null,
            ids: n ? n.ids : u.ids || (u.rule ? [u.rule] : []),
            box: n ? [n.x0, n.top, n.x1, n.bottom].map((v) => Math.round(v * 100) / 100) : null,
            vs_production: !n ? u.decision : inTable ? 'in-table' : d ? d.kind : truncated ? 'unknown' : 'agree',
            production_tex: d && d.old !== undefined ? d.old : null,
            scripts: rel, trace: u.trace || null,
          };
        });
      }
      return result;
    };
    window.__p7wrapped = true;
  }
  for (const [rel, path] of items) {
    try { await __try(path); } catch (e) { out[rel] = { err: String(e) }; continue; }
    const size = {};
    try { if (state.pdf) for (let i = 1; i <= state.pdf.numPages; i++) { const v = (await state.pdf.getPage(i)).getViewport({ scale: 1 }); size[i] = [v.width, v.height]; } } catch (e) {}
    const pages = {};
    ATLAS.pages.forEach((page) => {
      const fates = atlasFates(page).map(({ node, fate, reason }) => ({ ...node, fate, reason: reason || null }));
      pages[page.number] = {
        route: page.route, nodes: fates,
        glyphs: page.glyphs ? [...page.glyphs.values()] : [],
        l1: page.l1 ? { role_diffs: page.l1.roleDiff || [], orphans: page.l1.orphans || [] } : null,
        l2: page.l2 ? page.l2.diffs || [] : [],
        l3: page.__l3units || [],
        l3_skipped_scan: page.l3stats ? page.l3stats.skippedScan : null,
      };
    });
    const inRegion = (regs, pageNo, y0, y1) => regs.some((g) => {
      const h = (size[g.page] || [])[1];
      return h && g.page === Number(pageNo) && (y0 + y1) / 2 >= g.topRatio * h && (y0 + y1) / 2 <= (g.cutBottom || 1) * h;
    });
    out[rel] = { size, qs: state.questions.map((q) => {
      const regs = q.crop_regions || [];
      const ev = {};
      Object.entries(pages).forEach(([no, p]) => {
        if (!regs.some((g) => g.page === Number(no))) return;
        ev[no] = {
          route: p.route, l3_skipped_scan: p.l3_skipped_scan,
          nodes: p.nodes.filter((n) => inRegion(regs, no, n.y0, n.y1)),
          glyphs: p.glyphs.filter((g) => inRegion(regs, no, g.box[1], g.box[3])),
          l1: p.l1 ? { role_diffs: p.l1.role_diffs.filter((d) => inRegion(regs, no, d.y, d.y)), orphans: p.l1.orphans.filter((o) => inRegion(regs, no, o.y, o.y)) } : null,
          l2: p.l2.filter((d) => d.y !== undefined && inRegion(regs, no, d.y, d.y)),
          l3: p.l3.filter((u) => u.box ? inRegion(regs, no, u.box[1], u.box[3])
            : (u.ids || []).some((id) => { const n = p.nodes.find((m) => m.id === id); return n && inRegion(regs, no, n.y0, n.y1); })),
        };
      });
      return { sec: q.section || '', n: String(q.question_number), type: q.question_type || null, marks: q.marks ?? null, page: q.page,
        regs, figs: (q.figures || []).map((f) => ({ page: f.page, sub_part: f.sub_part || null })),
        text: q.text || '', parts: (q.sub_parts || []).map((p) => ({ label: p.label, marks: p.marks ?? null, text: p.text || '' })), evidence: ev };
    }) };
  }
  return JSON.stringify(out);
})()
