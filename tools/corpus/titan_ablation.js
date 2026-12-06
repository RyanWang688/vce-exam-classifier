// TITAN P1 消融（本地开发用，只在 dev 卷上跑）：同一批卷子，分别关掉某一层，比较题数、分值、小问和公式质量指标。
// await __ablate(rels, configs) -> [{ config, rel, n, marks, subs, overlineEq, unknown, warnings, mathChars, hash }]
// configs: { name: { outlineText: true, pathPoint: true, ... } }，键是 window.__adr2Off 的开关。
window.__ablate = async (rels, configs) => {
  const rows = [];
  for (const [name, off] of Object.entries(configs)) {
    window.__adr2Off = { ...off };
    for (const rel of rels) {
      const r = await __try(rel);
      const qs = state.questions || [];
      const texts = qs.flatMap((q) => [q.text || '', ...q.sub_parts.map((p) => p.text || '')]);
      const all = texts.join('\n');
      const maths = all.match(/\\\(.*?\\\)|\\\[.*?\\\]/gs) || [];
      let hash = 0;
      for (const ch of all) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
      rows.push({
        config: name, rel, n: r.n, marks: r.marks, subs: qs.reduce((s, q) => s + q.sub_parts.length, 0),
        overlineEq: (all.match(/\\overline\{=\}/g) || []).length,
        unknown: (all.match(/�/g) || []).length,
        warnings: qs.reduce((s, q) => s + (q.math_problems || []).length + q.sub_parts.reduce((t, p) => t + (p.math_problems || []).length, 0), 0),
        mathChars: maths.reduce((s, m) => s + m.length, 0),
        hash,
      });
    }
  }
  window.__adr2Off = undefined;
  return rows;
};
