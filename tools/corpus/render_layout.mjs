// Render LaTeX math segments with KaTeX in headless Chrome and return every visible character with its box.
// Used by the source-conservation audit (tools/corpus/srca.py) as an independent view of what the output says:
// the pipeline's own bookkeeping is not consulted. Input and output are JSON files kept outside the repo.
// Usage: node tools/corpus/render_layout.mjs <in.json> <out.json> [--port 9310]
//   in.json  = [{ "key": "...", "tex": "...", "display": true|false }, ...]
//   out.json = [{ "key", "ok", "error", "chars": [[ch, x0, y0, x1, y1, size], ...], "em": px }, ...]
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';

const [inFile, outFile] = process.argv.slice(2).filter((a) => !a.startsWith('--'));
const pi = process.argv.indexOf('--port');
const debugPort = pi >= 0 ? Number(process.argv[pi + 1]) : 9310;
const items = JSON.parse(fs.readFileSync(inFile, 'utf8'));
const chrome = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find((p) => fs.existsSync(p));
const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${path.join(os.tmpdir(), 'vce-render-' + debugPort)}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page;
for (let i = 0; i < 100 && !page; i++) { try { page = (await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json()).find((t) => t.type === 'page'); } catch { /* starting */ } await sleep(200); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let id = 0; const pending = new Map();
ws.onmessage = (m) => { const msg = JSON.parse(m.data); if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); } };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expression) => {
  const res = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (res.result?.exceptionDetails) throw new Error(JSON.stringify(res.result.exceptionDetails).slice(0, 400));
  return res.result?.result?.value;
};
// KaTeX refuses quirks mode: start from a standards-mode blank document.
await send('Page.enable');
await send('Page.navigate', { url: 'data:text/html,<!DOCTYPE html><html><head><meta charset=utf-8></head><body></body></html>' });
for (let i = 0; i < 50; i++) { await sleep(100); if (await evaluate(`document.compatMode === 'CSS1Compat' && document.readyState === 'complete'`)) break; }
// Same KaTeX build the app loads (index.html pins 0.16.11).
await evaluate(`new Promise((ok, bad) => {
  const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css'; document.head.append(css);
  const s = document.createElement('script'); s.src = 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js'; s.onload = ok; s.onerror = () => bad('katex load failed'); document.head.append(s);
  document.body.style.cssText = 'font-size:20px;width:6000px';
})`);
await evaluate(`document.fonts.ready.then(() => true)`);
const renderBatch = `(batch) => batch.map((it) => {
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:0;top:0;white-space:nowrap';
  document.body.append(host);
  try {
    katex.render(it.tex, host, { throwOnError: true, displayMode: !!it.display, strict: 'ignore' });
  } catch (e) { host.remove(); return { key: it.key, ok: false, error: String(e.message || e).slice(0, 200), chars: [] }; }
  const em = parseFloat(getComputedStyle(host.querySelector('.katex')).fontSize);
  const base = host.getBoundingClientRect();
  const chars = [];
  const html = host.querySelector('.katex-html');
  const walker = document.createTreeWalker(html, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const size = parseFloat(getComputedStyle(n.parentElement).fontSize);
    const t = n.textContent;
    for (let i = 0; i < t.length; i++) {
      const cp = t.codePointAt(i); const w = cp > 0xffff ? 2 : 1;
      const ch = String.fromCodePoint(cp);
      if (ch.trim()) {
        range.setStart(n, i); range.setEnd(n, i + w);
        const r = range.getBoundingClientRect();
        chars.push([ch, +(r.left - base.left).toFixed(2), +(r.top - base.top).toFixed(2), +(r.right - base.left).toFixed(2), +(r.bottom - base.top).toFixed(2), +size.toFixed(2)]);
      }
      i += w - 1;
    }
  }
  // Radicals and stretchy delimiters are drawn as SVG: record them as pseudo-characters so their extent is known.
  host.querySelectorAll('.sqrt > .vlist-t .svg-align, .hide-tail svg').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width > 0) chars.push(['√', +(r.left - base.left).toFixed(2), +(r.top - base.top).toFixed(2), +(r.left - base.left + Math.min(r.width, em * 0.8)).toFixed(2), +(r.bottom - base.top).toFixed(2), em]);
  });
  host.remove();
  return { key: it.key, ok: true, em, chars };
})`;
const out = [];
for (let i = 0; i < items.length; i += 200) {
  const batch = items.slice(i, i + 200);
  out.push(...await evaluate(`(${renderBatch})(${JSON.stringify(batch)})`));
}
fs.writeFileSync(outFile, JSON.stringify(out));
console.log(`rendered ${out.length}, failed ${out.filter((o) => !o.ok).length}`);
ws.close(); proc.kill(); process.exit(0);
