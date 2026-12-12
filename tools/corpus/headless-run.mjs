// Headless batch runner: runs the app's own rules pipeline on corpus papers in N headless Chrome instances
// in parallel, without a visible browser (no background-tab throttling), and writes the same result files
// as corpus-run.js (<key>.result.json, <key>.bank.json, crops) to an output folder.
//
// Usage (repo root):
//   node tools/corpus/headless-run.mjs --version <git commit> --out D:/workshop/vce-bank/run7 \
//        --split tools/corpus/split-2026-12-01-v3.json --set val [--workers 6] [--port 8700] [--no-resume] [--limit N]
//
// One Node process serves the repo (and tmp-fixtures junctions) over HTTP, receives results under /out/,
// starts the Chrome instances and hands out papers from one shared queue (a slow scan does not hold up the
// others). Each instance reloads the page every --recycle papers to keep memory flat. Resume: a paper whose
// result already carries the same version is skipped. Writes <out>/_run.json with the configuration,
// machine, wall time, throughput and peak memory so every run is reproducible and comparable.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import { startSampler } from './resource-sampler.mjs';

const sha256File = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');

const argv = process.argv.slice(2);
const opt = (name, def) => { const i = argv.indexOf(`--${name}`); return i >= 0 ? argv[i + 1] : def; };
const flag = (name) => argv.includes(`--${name}`);
const SCRIPT_ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', '..');
// --root <checkout>: serve the app from a frozen checkout (git worktree at the tested commit) instead of the live
// working tree. Without it, edits made while a run is going leak into later page loads (round 46 incident).
const ocrCacheDir = opt('ocr-cache', null) ? path.resolve(opt('ocr-cache')) : null;
if (ocrCacheDir && (ocrCacheDir + path.sep).toLowerCase().startsWith(SCRIPT_ROOT.toLowerCase() + path.sep)) {
  console.error('--ocr-cache must be outside the repository (it holds exam text)'); process.exit(2);
}
const ROOT = argv.includes('--root') ? path.resolve(argv[argv.indexOf('--root') + 1]) : SCRIPT_ROOT;
function checkoutCommit(dir) {
  try {
    let gitDir = path.join(dir, '.git');
    if (fs.statSync(gitDir).isFile()) gitDir = path.resolve(dir, fs.readFileSync(gitDir, 'utf8').replace(/^gitdir:\s*/, '').trim());
    const head = fs.readFileSync(path.join(gitDir, 'HEAD'), 'utf8').trim();
    if (!head.startsWith('ref:')) return head;
    const ref = head.slice(4).trim();
    const loose = path.join(gitDir, ref);
    if (fs.existsSync(loose)) return fs.readFileSync(loose, 'utf8').trim();
    const common = fs.existsSync(path.join(gitDir, 'commondir')) ? path.resolve(gitDir, fs.readFileSync(path.join(gitDir, 'commondir'), 'utf8').trim()) : gitDir;
    const packed = fs.readFileSync(path.join(common, 'packed-refs'), 'utf8').split('\n').find((l) => l.endsWith(' ' + ref));
    return packed ? packed.split(' ')[0] : null;
  } catch { return null; }
}
const version = opt('version');
const out = path.resolve(opt('out', ''));
const splitPath = opt('split');
const sets = (opt('set', 'val')).split(',');
const workers = Number(opt('workers', Math.max(1, Math.min(8, os.cpus().length >> 1))));
const port = Number(opt('port', 8700));
const recycle = Number(opt('recycle', 20));
const limit = Number(opt('limit', 0));
const resume = !flag('no-resume');
const chrome = opt('chrome', ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find((p) => fs.existsSync(p)));
// --regression [pieces]: run tests/regression.js (and paper-check, bank-check) headless and exit.
const regression = flag('regression');
if (!regression && (!version || !opt('out') || !splitPath)) { console.error('need --version --out --split (or --regression)'); process.exit(2); }
if (!regression) fs.mkdirSync(out, { recursive: true });
// disk guard: warn below 20 GB free on the output drive, refuse to start a new snapshot below 5 GB
if (!regression) {
  const st = fs.statfsSync(out);
  const freeGb = (st.bavail * st.bsize) / 2 ** 30;
  if (freeGb < 5) { console.error(`only ${freeGb.toFixed(1)} GB free on ${path.parse(out).root}; refusing to start a new snapshot (run tools/snapshot_housekeeping.py prune)`); process.exit(2); }
  if (freeGb < 20) console.log(`${'!'.repeat(70)}\n!! LOW DISK: ${freeGb.toFixed(1)} GB free on ${path.parse(out).root}\n${'!'.repeat(70)}`);
}
// Shared image cache (default <out>/../_assets): snapshot/figure images are stored once, named by content hash
// (ab/<sha256>.jpg); each run lists its images in <out>/_assets.manifest and its bank.json "file" fields point
// there (../_assets/ab/<sha256>.jpg). --no-assets keeps the old behaviour (images inside the snapshot folder).
const assetsDir = regression || flag('no-assets') ? null : path.resolve(opt('assets', path.join(path.dirname(out), '_assets')));
const assetMap = new Map(); // original file name -> path relative to assetsDir
const isImage = (name) => /\.(jpe?g|png)$/i.test(name);
function storeAsset(name, buf) {
  const hash = crypto.createHash('sha256').update(buf).digest('hex');
  const rel = `${hash.slice(0, 2)}/${hash}${path.extname(name).toLowerCase()}`;
  const file = path.join(assetsDir, rel);
  if (!fs.existsSync(file)) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const tmp = `${file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, buf);
    try { fs.renameSync(tmp, file); } catch { fs.rmSync(tmp, { force: true }); }
  } else {
    fs.utimesSync(file, new Date(), new Date()); // fresh mtime: the cleaner never removes assets younger than 2 h
  }
  assetMap.set(name, rel);
  fs.appendFileSync(path.join(out, '_assets.manifest'), `${name}\t${rel}\n`);
}
if (assetsDir && fs.existsSync(path.join(out, '_assets.manifest'))) { // resumed run
  for (const line of fs.readFileSync(path.join(out, '_assets.manifest'), 'utf8').split('\n')) {
    const [name, rel] = line.split('\t'); if (name && rel) assetMap.set(name, rel);
  }
}
const servedCommit = checkoutCommit(ROOT);
if (!regression && argv.includes('--root') && !(servedCommit || '').startsWith(String(version).split('+')[0])) {
  console.error(`--root ${ROOT} is at ${servedCommit}, not ${version}: refusing to label results with the wrong version`);
  process.exit(2);
}
if (!regression && !argv.includes('--root')) console.log('warning: serving the live working tree; edits during the run will leak into results (use --root <frozen checkout>)');

const split = regression ? { papers: [] } : JSON.parse(fs.readFileSync(splitPath, 'utf8'));
let items = split.papers.filter((p) => sets.includes(p.set)).map((p) => ({ rel: p.rel, sha: p.sha, base: p.base || 'corpus', ext: path.extname(p.rel).toLowerCase() }));
if (limit) items = items.slice(0, limit);
// P8 tier 3 gate: a frozen full run (val included, or 300+ papers) is only for a candidate that passed tier 1
// (regression) and tier 2 (stratified sample). --gate <docs/eval/gates/<commit>.json> must show both PASS for this
// commit; --no-gate "<reason>" overrides and the reason is written into _run.json.
let gateInfo = null;
if (!regression && argv.includes('--root') && (sets.includes('val') || items.length >= 300)) {
  if (opt('no-gate')) gateInfo = { overridden: opt('no-gate') };
  else {
    const gateFile = opt('gate');
    let g = null;
    try { g = JSON.parse(fs.readFileSync(gateFile, 'utf8')); } catch { /* missing or unreadable */ }
    const ok = g && String(servedCommit || '').startsWith(String(g.commit || '-')) && g.tier1?.status === 'PASS' && g.tier2?.status === 'PASS';
    if (!ok) {
      console.error(`tier 3 refused: ${gateFile || '(no --gate)'} does not show tier 1 and tier 2 PASS for ${servedCommit} (python tools/corpus/tier_gate.py status --commit <c>)`);
      process.exit(2);
    }
    gateInfo = { file: gateFile, sha256: sha256File(gateFile), tier1: g.tier1.status, tier2: g.tier2.status };
  }
}
// --shuffle <seed>: process in a seeded random order (determinism tests: results must not depend on order).
if (opt('shuffle')) {
  let seed = Number(opt('shuffle')) || 1;
  const rand = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  for (let i = items.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [items[i], items[j]] = [items[j], items[i]]; }
}
const done = (item) => {
  const f = path.join(out, `${item.sha.slice(0, 12)}.result.json`);
  if (!resume || !fs.existsSync(f)) return false;
  try { return JSON.parse(fs.readFileSync(f, 'utf8')).version === version; } catch { return false; }
};
// ---------- immutable run: id, lock, fingerprints ----------
let browserVersion = null;
const runId = `${version}-${new Date().toISOString().replace(/[:.]/g, '')}-${process.pid}`;
const ocrCacheStats = { writes: 0, rejected_invalid: 0, existing_same: 0, existing_differs: 0 };
const FINGERPRINT_FILES = ['index.html', 'tools/corpus/corpus-run.js'];
const fingerprint = () => Object.fromEntries(FINGERPRINT_FILES.map((f) => [f, fs.existsSync(path.join(ROOT, f)) ? sha256File(path.join(ROOT, f)) : null]));
const startPrint = regression ? null : fingerprint();
const lockFile = regression ? null : path.join(out, '_run.lock');
if (lockFile) {
  if (fs.existsSync(lockFile)) {
    const other = JSON.parse(fs.readFileSync(lockFile, 'utf8'));
    let alive = false;
    try { process.kill(other.pid, 0); alive = true; } catch { /* not running */ }
    if (alive) { console.error(`another run (${other.run_id}, pid ${other.pid}) is writing to ${out}; refusing`); process.exit(2); }
    if (other.version !== version) { console.error(`${out} holds results of ${other.version}; use a new folder for ${version}`); process.exit(2); }
  }
  fs.writeFileSync(lockFile, JSON.stringify({ run_id: runId, pid: process.pid, version, started: new Date().toISOString() }));
}
// inputs must match the manifest's fingerprints (no silently replaced files)
const inputMismatch = [];
if (!regression && !flag('skip-input-check')) {
  for (const item of items) {
    const file = path.join(ROOT, 'tmp-fixtures', item.base || 'corpus', item.rel);
    if (!fs.existsSync(file)) inputMismatch.push({ rel: item.rel, problem: 'missing' });
    else if (sha256File(file) !== item.sha) inputMismatch.push({ rel: item.rel, problem: 'sha differs' });
  }
  if (inputMismatch.length) { console.error(`${inputMismatch.length} inputs differ from the manifest, e.g. ${JSON.stringify(inputMismatch.slice(0, 3))}; refusing`); process.exit(2); }
}
const queue = items.filter((item) => !done(item));
console.log(`${items.length} papers, ${items.length - queue.length} already done for ${version}, ${queue.length} to run, ${workers} workers`);

// ---------- HTTP: static files + result receiver ----------
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.css': 'text/css',
  '.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.wasm': 'application/wasm', '.docx': 'application/octet-stream', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://x');
  const rel = decodeURIComponent(url.pathname);
  res.setHeader('Access-Control-Allow-Origin', '*');
  // --ocr-cache <dir>（TITAN P5）：OCR 结果缓存，键由页面代码算（图像哈希链 + 阶段 + 引擎版本）。目录放在仓库外：里面是试卷文字。
  if (ocrCacheDir && rel.startsWith('/__ocr/')) {
    const key = path.basename(rel);
    if (!/^[0-9a-f]{64}$/.test(key)) { res.statusCode = 400; return res.end(); }
    const file = path.join(ocrCacheDir, key.slice(0, 2), `${key}.json`);
    if (req.method === 'POST') {
      const chunks = [];
      req.on('data', (c) => chunks.push(c));
      // P8: only well-formed entries, written atomically (tmp + rename), never overwriting an existing entry; an
      // existing entry that differs from a fresh recognition is counted (reproducibility evidence in _run.json).
      req.on('end', () => {
        const buf = Buffer.concat(chunks);
        let okShape = false;
        try { const j = JSON.parse(buf.toString('utf8')); okShape = typeof j.text === 'string' && Array.isArray(j.lines); } catch { /* invalid */ }
        if (!okShape) { ocrCacheStats.rejected_invalid += 1; res.statusCode = 400; return res.end(); }
        if (fs.existsSync(file)) {
          ocrCacheStats[fs.readFileSync(file).equals(buf) ? 'existing_same' : 'existing_differs'] += 1;
          return res.end('exists');
        }
        fs.mkdirSync(path.dirname(file), { recursive: true });
        const tmp = `${file}.${process.pid}.tmp`;
        fs.writeFileSync(tmp, buf);
        try { fs.renameSync(tmp, file); ocrCacheStats.writes += 1; } catch { fs.rmSync(tmp, { force: true }); }
        res.end('ok');
      });
      return;
    }
    if (!fs.existsSync(file)) { res.statusCode = 404; return res.end(); }
    res.setHeader('Content-Type', 'application/json');
    return fs.createReadStream(file).pipe(res);
  }
  if (rel.startsWith('/out/')) {
    const file = path.join(out, path.basename(rel));
    if (req.method === 'POST') {
      const chunks = [];
      req.on('data', (c) => chunks.push(c));
      req.on('end', () => {
        const buf = Buffer.concat(chunks);
        if (assetsDir && isImage(file)) storeAsset(path.basename(file), buf); else fs.writeFileSync(file, buf);
        res.end('ok');
      });
      return;
    }
    const mapped = assetsDir && assetMap.get(path.basename(file));
    const served = mapped ? path.join(assetsDir, mapped) : file;
    if (!fs.existsSync(served)) { res.statusCode = 404; return res.end(); }
    return fs.createReadStream(served).pipe(res);
  }
  const file = path.join(ROOT, rel === '/' ? 'index.html' : rel);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.statusCode = 404; return res.end(); }
  res.setHeader('Content-Type', TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream');
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(port, '127.0.0.1', r));

// ---------- Chrome DevTools Protocol ----------
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function cdp(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  let id = 0;
  const pending = new Map();
  const listeners = [];
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id && pending.has(msg.id)) { const { resolve, reject } = pending.get(msg.id); pending.delete(msg.id); msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result); }
    else listeners.forEach((fn) => fn(msg));
  };
  return {
    send: (method, params = {}) => new Promise((resolve, reject) => { const i = ++id; pending.set(i, { resolve, reject }); ws.send(JSON.stringify({ id: i, method, params })); }),
    on: (fn) => listeners.push(fn),
    close: () => ws.close(),
  };
}

async function startChrome(n) {
  const debugPort = port + 100 + n;
  const profile = path.join(os.tmpdir(), `vce-headless-${port}-${n}`);
  const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${profile}`, '--no-first-run',
    '--no-default-browser-check', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--mute-audio', 'about:blank'], { stdio: 'ignore' });
  for (let i = 0; i < 100; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
      const page = list.find((t) => t.type === 'page');
      if (page) {
        if (!browserVersion) { try { browserVersion = (await (await fetch(`http://127.0.0.1:${debugPort}/json/version`)).json()).Browser; } catch { /* optional */ } }
        return { proc, client: await cdp(page.webSocketDebuggerUrl) };
      }
    } catch { /* not up yet */ }
    await sleep(200);
  }
  throw new Error('chrome did not start');
}

async function evaluate(client, expression) {
  const r = await client.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}

async function loadPage(client) {
  await client.send('Page.enable');
  await client.send('Runtime.enable');
  await client.send('Page.navigate', { url: `http://127.0.0.1:${port}/index.html?t=${Date.now()}` });
  for (let i = 0; i < 300; i++) {
    await sleep(200);
    try { if (await evaluate(client, `typeof analyzeCurrent === 'function' && typeof memoryDriver === 'function' && document.readyState === 'complete'`)) break; } catch { /* navigating */ }
  }
  await evaluate(client, `new Promise((r, j) => { const s = document.createElement('script'); s.src = '/tools/corpus/corpus-run.js?' + Date.now(); s.onload = r; s.onerror = j; document.head.append(s); })`);
  if (ocrCacheDir) await evaluate(client, `window.__ocrCacheUrl = '/__ocr/'`);
  // --witness-url /tmp-fixtures/<dir>/: AEGIS candidate, per-paper glyph witness sidecars (tools/decipher/witness_sidecar.py)
  if (opt('witness-url', null)) await evaluate(client, `window.__witnessUrl = ${JSON.stringify(opt('witness-url'))}`);
}

if (regression) {
  const only = opt('regression') && !opt('regression').startsWith('--') ? opt('regression').split(',') : null;
  const { proc, client } = await startChrome(0);
  const t0 = Date.now();
  let failed = 0;
  try {
    await loadPage(client);
    const load = (file, ready) => evaluate(client, `new Promise((r) => { ${ready} = null; const s = document.createElement('script'); s.src = '/tests/${file}?' + Date.now(); document.head.append(s); const t = setInterval(() => { if (${ready}) { clearInterval(t); r(true); } }, 500); })`);
    await evaluate(client, `window.regressionOnly = ${JSON.stringify(only)}`);
    await load('regression.js', 'window.regressionReport');
    const report = await evaluate(client, 'window.regressionReport');
    report.forEach((r) => console.log(`${r.ok ? 'PASS' : r.missing ? 'MISSING' : 'FAIL'} ${r.file}${r.ok ? '' : '  ' + r.failures.join(' | ')}${(r.known || []).length ? '  KNOWN: ' + r.known.join(' | ') : ''}`));
    failed += report.filter((r) => !r.ok).length;
    // missing fixtures are never counted as passed: report them apart from the cases that actually ran
    const ran = report.filter((r) => !r.missing);
    console.log(`regression: ${ran.filter((r) => r.ok).length} / ${ran.length} run cases passed; ${report.length - ran.length} MISSING fixtures (not run, not passed)`);
    if (!only) {
      await load('paper-check.js', 'window.paperCheckReport');
      await load('bank-check.js', 'window.bankCheckReport');
      const paper = await evaluate(client, 'window.paperCheckReport');
      const bankFailures = await evaluate(client, 'window.bankCheckReport.failures');
      console.log(`paper-check failures: ${paper.length}; bank-check failures: ${bankFailures.length}`);
      [...paper, ...bankFailures].forEach((f) => console.log('  ', typeof f === 'string' ? f : JSON.stringify(f)));
    }
  } finally {
    client.close();
    proc.kill();
    server.close();
  }
  console.log(`${Math.round((Date.now() - t0) / 1000)} s`);
  process.exit(failed ? 1 : 0);
}

// ---------- run ----------
const started = Date.now();
let finished = 0;
let inFlight = 0;
let failedRuns = 0;
const toRun = queue.length;
let peakRss = 0;
const results = [];
const monitor = setInterval(() => {
  const used = os.totalmem() - os.freemem();
  peakRss = Math.max(peakRss, used);
}, 1000);
// this run's Chrome processes are recognised by their profile directory (vce-headless-<port>-<n>)
const sampler = regression ? null : startSampler(`vce-headless-${port}-`, Number(opt('sample-ms') || 10000));

async function worker(n) {
  const { proc, client } = await startChrome(n);
  try {
    await loadPage(client);
    let sinceLoad = 0;
    while (queue.length) {
      const item = queue.shift();
      inFlight += 1;
      if (sinceLoad >= recycle) { await loadPage(client); sinceLoad = 0; }
      const t = Date.now();
      const concurrent = inFlight; // papers already running on other instances when this one started
      let ok = true;
      try {
        await evaluate(client, `__corpusRun({ version: ${JSON.stringify(version)}, items: [${JSON.stringify(item)}], out: 'http://127.0.0.1:${port}/out/', resume: false })`);
      } catch (e) {
        ok = false;
        console.log(`worker ${n} failed on ${item.rel}: ${e.message}; reloading`);
        await loadPage(client); sinceLoad = 0;
      }
      inFlight -= 1;
      sinceLoad += 1;
      finished += 1;
      if (!ok) failedRuns += 1;
      results.push({ rel: item.rel, wall_ms: Date.now() - t, start_s: Math.round((t - started) / 1000), concurrent, worker: n, runner_ok: ok });
      // completed + failed + in flight + queued always equals the papers to run
      if (finished % 10 === 0 || !queue.length) {
        console.log(`completed ${finished - failedRuns}, failed ${failedRuns}, in flight ${inFlight}, queued ${queue.length} / total ${toRun} (${((Date.now() - started) / 1000).toFixed(0)} s)`);
      }
    }
  } finally {
    client.close();
    proc.kill();
  }
}

await Promise.all(Array.from({ length: Math.min(workers, Math.max(1, queue.length)) }, (_, n) => worker(n)));
clearInterval(monitor);
const resources = sampler ? sampler.stop() : null;
server.close();
const wall = (Date.now() - started) / 1000;
const endPrint = fingerprint();
const integrity = JSON.stringify(endPrint) === JSON.stringify(startPrint) && servedCommit && String(servedCommit).startsWith(String(version).split('+')[0]) && argv.includes('--root')
  ? 'ok' : (JSON.stringify(endPrint) !== JSON.stringify(startPrint) ? 'FAILED: served code changed during the run' : 'unverified: not served from a frozen --root checkout at the tested commit');
const summary = {
  run_id: runId, integrity, code_fingerprint_start: startPrint, code_fingerprint_end: endPrint,
  split_sha256: sha256File(splitPath), inputs_verified: !flag('skip-input-check'), browser: browserVersion,
  argv,
  version, served_root: ROOT, served_commit: servedCommit, split: path.basename(splitPath), sets, workers, recycle, resume, papers: items.length, ran: results.length,
  wall_seconds: Math.round(wall), papers_per_minute: results.length ? +(results.length / wall * 60).toFixed(2) : 0,
  runner_failed: failedRuns,
  gate: gateInfo, ocr_cache: ocrCacheDir ? { dir: ocrCacheDir, ...ocrCacheStats } : null,
  paper_wall_ms: (() => {
    const xs = results.map((r) => r.wall_ms).sort((a, b) => a - b);
    const q = (p) => (xs.length ? xs[Math.min(xs.length - 1, Math.floor(p * xs.length))] : null);
    return { p50: q(0.5), p95: q(0.95), p99: q(0.99), max: xs[xs.length - 1] ?? null };
  })(),
  machine: { cpus: os.cpus().length, cpu: os.cpus()[0].model, ram_gb: +(os.totalmem() / 2 ** 30).toFixed(1), system_ram_used_peak_gb: +(peakRss / 2 ** 30).toFixed(1), node: process.version, chrome },
  resources: resources && { ...resources, samples: undefined },
  date: new Date().toISOString(), per_paper: results,
};
// point bank.json image references at the shared cache (relative, so path.join(snapshotDir, file) still works)
if (assetsDir && assetMap.size) {
  const relDir = path.relative(out, assetsDir).split(path.sep).join('/');
  for (const f of fs.readdirSync(out).filter((n) => n.endsWith('.bank.json'))) {
    const bank = JSON.parse(fs.readFileSync(path.join(out, f), 'utf8'));
    let changed = false;
    for (const a of bank.assets || []) {
      const rel = a.file && assetMap.get(a.file);
      if (rel) { a.file = `${relDir}/${rel}`; a.sha256 = path.basename(rel).split('.')[0]; changed = true; }
    }
    if (changed) fs.writeFileSync(path.join(out, f), JSON.stringify(bank));
  }
  summary.assets = { dir: assetsDir, files: assetMap.size, unique: new Set(assetMap.values()).size };
}
fs.writeFileSync(path.join(out, '_run.json'), JSON.stringify(summary, null, 1));
if (resources) fs.writeFileSync(path.join(out, '_resources.json'), JSON.stringify(resources));
console.log(`done: ${results.length} papers in ${Math.round(wall)} s (${summary.papers_per_minute}/min), system RAM in use at peak ${summary.machine.system_ram_used_peak_gb} GB`);
if (lockFile && fs.existsSync(lockFile)) fs.unlinkSync(lockFile);
console.log(`run ${runId}: integrity ${integrity}`);
// housekeeping (compare -> publish -> prune, tools/snapshot_housekeeping.py); --no-housekeeping skips it.
// Its outcome never changes this run's exit code. Python: $VCE_PYTHON, else python on PATH.
if (!flag('no-housekeeping') && integrity === 'ok') {
  const { spawnSync } = await import('node:child_process');
  const py = [process.env.VCE_PYTHON, 'python3', 'python'].filter(Boolean)
    .find((p) => spawnSync(p, ['--version'], { encoding: 'utf8' }).status === 0);
  const hk = path.join(SCRIPT_ROOT, 'tools', 'snapshot_housekeeping.py');
  if (!py) console.log(`housekeeping skipped: no python found (set VCE_PYTHON); run it by hand: python ${hk} run --latest ${path.basename(out)}`);
  else spawnSync(py, ['-X', 'utf8', hk, 'run', '--latest', path.basename(out), '--bank-root', path.dirname(out)], { stdio: 'inherit', cwd: SCRIPT_ROOT });
}
process.exit(integrity === "ok" || !argv.includes("--root") ? 0 : 3);
