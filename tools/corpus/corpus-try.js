// 单卷测试（本地用）：用当前代码分析语料库里的一份卷子，返回题数、分数和每题分值，不写题库。
window.__try = async (rel) => {
  bank.use(memoryDriver());
  $('provider').value = 'rules'; $('provider').dispatchEvent(new Event('change'));
  if ($('handwriting')) $('handwriting').checked = false;
  const blob = await (await fetch('/tmp-fixtures/corpus/' + rel.split('/').map(encodeURIComponent).join('/'))).blob();
  const d = new DataTransfer();
  d.items.add(new File([blob], rel.split('/').pop(), { type: /\.docx$/i.test(rel) ? 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' : 'application/pdf' }));
  $('file').files = d.files; $('file').dispatchEvent(new Event('change', { bubbles: true }));
  await new Promise((r) => setTimeout(r, 200));
  await analyzeCurrent(); clearTimeout(bankTimer);
  const qs = state.questions || [];
  return {
    rel, n: qs.length, marks: qs.reduce((s, q) => s + (q.marks || 0), 0), subject: state.paper && state.paper.subject, type: state.paper && state.paper.paper_type,
    cover: state.meta.cover_check || '', err: $('error').hidden ? '' : $('error').textContent.slice(0, 120),
    q: qs.map((q) => `${(q.section || '').slice(-1)}${q.question_number}:${q.marks}${q.marks_mismatch ? '!' : ''}${q.sub_parts.length ? `[${q.sub_parts.map((p) => `${p.label}=${p.marks}`).join(' ')}]` : ''}`),
  };
};
window.__tryMany = async (rels) => { const out = []; for (const rel of rels) { const r = await __try(rel); out.push(`${r.n}q ${r.marks}m ${r.type || ''} ${r.err ? 'ERR ' : ''}${r.cover ? 'COVER ' : ''}| ${rel}`); } return out; };
