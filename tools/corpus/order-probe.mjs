// Determinism probe: analyse papers one after another in ONE page (same OCR worker), in a given order,
// and print each result. The same paper listed twice must give the same result if processing is independent
// of what ran before. Usage: node tools/corpus/order-probe.mjs <rel> [<rel> ...] [--port 8820]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';

const argv = process.argv.slice(2);
const pi = argv.indexOf('--port');
const port = pi >= 0 ? Number(argv[pi + 1]) : 8820;
const rels = argv.filter((a, i) => !a.startsWith('--') && (pi < 0 || i !== pi + 1) && argv[i - 1] !== '--eval');
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', '..');
const chrome = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find((p) => fs.existsSync(p));
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.json': 'application/json', '.pdf': 'application/pdf', '.wasm': 'application/wasm' };
const server = http.createServer((req, res) => {
  const file = path.join(ROOT, decodeURIComponent(new URL(req.url, 'http://x').pathname));
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.statusCode = 404; return res.end(); }
  res.setHeader('Content-Type', TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream');
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(port, '127.0.0.1', r));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const debugPort = port + 100;
const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${path.join(os.tmpdir(), 'vce-probe-' + port)}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
let page;
for (let i = 0; i < 100 && !page; i++) { try { page = (await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json()).find((t) => t.type === 'page'); } catch { /* */ } await sleep(200); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let id = 0; const pending = new Map();
ws.onmessage = (m) => { const msg = JSON.parse(m.data); if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); } };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expression) => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.result?.value;
await send('Page.navigate', { url: `http://127.0.0.1:${port}/index.html` });
for (let i = 0; i < 300; i++) { await sleep(200); if (await evaluate(`typeof analyzeCurrent === 'function' && document.readyState === 'complete'`)) break; }
await evaluate(`new Promise((r) => { const s = document.createElement('script'); s.src = '/tools/corpus/corpus-try.js'; s.onload = r; document.head.append(s); })`);
// --eval "<js expression>": after analysing the first paper, evaluate an expression in the page and print it (debugging).
const ei = argv.indexOf('--eval');
if (ei >= 0) {
  await evaluate(`__try(${JSON.stringify(rels[0])})`);
  await evaluate(`new Promise((r) => { const s = document.createElement('script'); s.src = '/tools/corpus/ocr_route_experiment.js?' + Date.now(); s.onload = r; document.head.append(s); })`);
  await evaluate(`new Promise((r) => { const s = document.createElement('script'); s.src = '/tools/corpus/glyph_dump.js?' + Date.now(); s.onload = r; document.head.append(s); })`);
  await evaluate(`new Promise((r) => { const s = document.createElement('script'); s.src = '/tools/corpus/outline_probe.js?' + Date.now(); s.onload = r; document.head.append(s); })`);
  await evaluate(`new Promise((r) => { const s = document.createElement('script'); s.src = '/tools/corpus/titan_ablation.js?' + Date.now(); s.onload = r; document.head.append(s); })`);
  console.log(JSON.stringify(await evaluate(argv[ei + 1]), null, 1));
  ws.close(); proc.kill(); server.close(); process.exit(0);
}
for (const rel of rels) {
  const r = await evaluate(`__try(${JSON.stringify(rel)}).then((x) => ({ n: x.n, marks: x.marks, q: x.q.join(' ') }))`);
  console.log(`${rel}: ${r.n} questions ${r.marks} marks`);
}
ws.close(); proc.kill(); server.close(); process.exit(0);
