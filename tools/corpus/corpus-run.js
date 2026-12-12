// 训练语料批量跑卷：逐份用算法模式分析，题目记录和裁图 POST 到本机的接收程序（tests/classification/receive_many.py），不进浏览器题库。语料和结果都不进仓库，用法见 tools/corpus/README.md。
// version：生成这批结果的代码版本（git 提交号），写进每份结果，不同版本的结果不能混在一起统计。
// resume：已经有同一版本结果的卷子跳过（断点续跑）。只跑某个数据集：only 传清单里的路径。
window.__corpusRun = async ({ from = 0, to = Infinity, only = null, out = 'http://127.0.0.1:8622/', version = null, resume = true, items = null } = {}) => {
  if (!version) throw new Error("请传入 version（当前代码的 git 提交号），例如 __corpusRun({ version: '9970a72' })");
  // items：直接传入卷子清单（{ rel, sha, base, ext }，base 是 tmp-fixtures 下的目录名），不传就读 corpus-list.json。
  const list = items || await (await fetch('/tmp-fixtures/corpus-list.json?x=' + Date.now())).json();
  const run = window.__corpus = { done: false, index: from, total: list.length, log: [], stop: false };
  // 写本地题库偶尔会连接失败，重试三次。
  const post = async (name, body) => {
    for (let attempt = 0; ; attempt++) {
      try { const r = await fetch(out + encodeURIComponent(name), { method: 'POST', body }); if (r.ok) return r; throw new Error(r.status); }
      catch (e) { if (attempt >= 2) throw e; await new Promise((r) => setTimeout(r, 800)); }
    }
  };
  bank.use(memoryDriver()); // 不写浏览器题库，结果直接写到本地文件夹
  $('provider').value = 'rules';
  $('provider').dispatchEvent(new Event('change'));
  if ($('handwriting')) $('handwriting').checked = false;
  for (let i = from; i < Math.min(to, list.length); i++) {
    if (run.stop) break;
    const item = list[i];
    if (only && !only.includes(item.rel)) continue;
    run.index = i;
    const key = item.sha.slice(0, 12);
    const started = performance.now();
    const entry = { i, rel: item.rel, sha: item.sha, key, version };
    if (resume) {
      try {
        const done = await fetch(`${out}${key}.result.json`);
        if (done.ok && (await done.json()).version === version) { run.skipped = (run.skipped || 0) + 1; continue; }
      } catch (e) { /* 读不到就重跑 */ }
    }
    try {
      // AEGIS 候选：跨文档字形证人旁路文件（只在设置了 window.__witnessUrl 时加载；没有对应文件就不起作用）。
      window.__witness = null;
      window.__witnessStats = null;
      if (window.__witnessUrl && item.sha) {
        try { const w = await fetch(`${window.__witnessUrl}${item.sha.slice(0, 12)}.json`); if (w.ok) window.__witness = await w.json(); } catch (e) { /* 没有证人 */ }
      }
      const blob = await (await fetch(`/tmp-fixtures/${item.base || 'corpus'}/` + item.rel.split('/').map(encodeURIComponent).join('/'))).blob();
      const type = item.ext === '.pdf' ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
      const name = item.rel.split('/').pop();
      const transfer = new DataTransfer();
      transfer.items.add(new File([blob], name, { type }));
      $('file').files = transfer.files;
      $('file').dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 200));
      await analyzeCurrent();
      clearTimeout(bankTimer);
      entry.ms = Math.round(performance.now() - started);
      entry.error = $('error').hidden ? '' : $('error').textContent.slice(0, 300);
      entry.warning = $('warning').hidden ? '' : $('warning').textContent.slice(0, 300);
      entry.cover = state.meta.cover_check || '';
      entry.paper = state.paper || null;
      if (window.__witnessUrl) entry.witness = { loaded: !!window.__witness, version: window.__witness ? window.__witness.version : null, ...(window.__witnessStats || {}) };
      const qs = state.questions || [];
      entry.n = qs.length;
      entry.marks = qs.reduce((s, q) => s + (q.marks || 0), 0);
      entry.noMarks = qs.filter((q) => q.marks == null).length;
      entry.noSnapshot = qs.filter((q) => !q.snapshot).length;
      entry.review = qs.filter(needsReview).length;
      entry.other = qs.filter((q) => q.topic === OTHER_TOPIC).length;
      entry.cropFlags = qs.reduce((s, q) => s + (q.crop_flags || []).length, 0);
      entry.sections = [...new Set(qs.map((q) => q.section || ''))];
      entry.numbers = qs.map((q) => `${(q.section || '').slice(-1)}${q.question_number}`).join(',');
      entry.pages = state.pdf ? state.pdf.numPages : null;
      // 资源分析：OCR 各阶段的调用次数和耗时（index.html 的 ocr_resources），以及页面 JS 堆（不含 OCR worker 线程的内存）。
      entry.ocr = (state.meta && state.meta.ocr_resources) || null;
      entry.js_heap_mb = performance.memory ? Math.round(performance.memory.usedJSHeapSize / 2 ** 20) : null;
      if (qs.length && state.paper) {
        const { paper, questions, assets } = currentPaperRecords();
        const files = [];
        for (const asset of assets) {
          if (asset.kind === 'source') continue;
          const ext = asset.mime === 'image/png' ? '.png' : asset.mime === 'image/jpeg' ? '.jpg' : '';
          const file = `${key}__${asset.id.replace(/[^\w.-]+/g, '_').slice(-90)}${ext}`;
          await post(file, asset.blob);
          files.push({ id: asset.id, kind: asset.kind, owner: asset.owner, mime: asset.mime, size: asset.size, file });
        }
        paper.corpus = { rel: item.rel, sha: item.sha };
        await post(`${key}.bank.json`, new Blob([JSON.stringify({ paper, questions, assets: files })], { type: 'application/json' }));
      }
    } catch (e) {
      entry.error = `运行失败：${e.message || e}`;
      entry.ms = Math.round(performance.now() - started);
    }
    run.log.push(entry);
    await post(`${key}.result.json`, new Blob([JSON.stringify(entry)], { type: 'application/json' }));
  }
  run.done = true;
};
