// Resource sampler for headless runs (Windows). Every `everyMs` it records:
//   ours_mb    working set of this run's Chrome processes (command line contains the run's profile prefix)
//   others     the largest other processes by working set (to attribute load to other experiments honestly)
//   cpu_pct    whole-machine CPU use since the previous sample (os.cpus() deltas)
//   avail_mb, pages_per_sec, committed_mb   from the OS memory counters (paging pressure)
// Sampling costs one short PowerShell call per sample; it never touches processes it does not own.
import os from 'node:os';
import { execFile } from 'node:child_process';

const PS = `$p = Get-CimInstance Win32_Process | Select-Object ProcessId,Name,WorkingSetSize,CommandLine;
$m = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory | Select-Object AvailableMBytes,PagesPersec,CommittedBytes;
@{p=$p; m=$m} | ConvertTo-Json -Compress -Depth 3`;

function cpuTimes() {
  return os.cpus().reduce((acc, c) => {
    const t = c.times;
    acc.idle += t.idle;
    acc.total += t.user + t.nice + t.sys + t.irq + t.idle;
    return acc;
  }, { idle: 0, total: 0 });
}

export function startSampler(profilePrefix, everyMs = 10000) {
  const samples = [];
  let prev = cpuTimes();
  let busy = false;
  const t0 = Date.now();
  const take = () => {
    if (busy) return;
    busy = true;
    execFile('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', PS], { maxBuffer: 64 * 2 ** 20, windowsHide: true }, (err, stdout) => {
      busy = false;
      const now = cpuTimes();
      const cpu = now.total > prev.total ? 100 * (1 - (now.idle - prev.idle) / (now.total - prev.total)) : null;
      prev = now;
      if (err) return;
      try {
        const { p, m } = JSON.parse(stdout);
        const procs = Array.isArray(p) ? p : [p];
        let ours = 0;
        const byName = new Map();
        for (const x of procs) {
          const ws = Number(x.WorkingSetSize) || 0;
          if ((x.CommandLine || '').includes(profilePrefix)) { ours += ws; continue; }
          byName.set(x.Name, (byName.get(x.Name) || 0) + ws);
        }
        const others = [...byName.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6).map(([name, ws]) => [name, Math.round(ws / 2 ** 20)]);
        samples.push({
          t: Math.round((Date.now() - t0) / 1000), ours_mb: Math.round(ours / 2 ** 20), cpu_pct: cpu === null ? null : Math.round(cpu),
          avail_mb: m.AvailableMBytes, pages_per_sec: m.PagesPersec, committed_mb: Math.round(Number(m.CommittedBytes) / 2 ** 20), others,
        });
      } catch { /* a malformed sample is skipped, never fatal */ }
    });
  };
  take();
  const timer = setInterval(take, everyMs);
  return {
    stop() {
      clearInterval(timer);
      const q = (xs, p) => { const s = xs.filter((v) => v !== null).sort((a, b) => a - b); return s.length ? s[Math.min(s.length - 1, Math.floor(p * s.length))] : null; };
      const col = (k) => samples.map((s) => s[k]);
      const peakAt = samples.reduce((best, s) => (!best || s.ours_mb > best.ours_mb ? s : best), null);
      const tightest = samples.reduce((best, s) => (!best || s.avail_mb < best.avail_mb ? s : best), null);
      return {
        every_ms: everyMs, n: samples.length,
        ours_mb: { p50: q(col('ours_mb'), 0.5), p95: q(col('ours_mb'), 0.95), max: q(col('ours_mb'), 1) },
        cpu_pct: { p50: q(col('cpu_pct'), 0.5), p95: q(col('cpu_pct'), 0.95) },
        avail_mb_min: tightest ? tightest.avail_mb : null,
        pages_per_sec: { p50: q(col('pages_per_sec'), 0.5), p95: q(col('pages_per_sec'), 0.95), max: q(col('pages_per_sec'), 1) },
        others_at_lowest_available: tightest ? tightest.others : null,
        ours_at_peak: peakAt ? { t: peakAt.t, ours_mb: peakAt.ours_mb, others: peakAt.others } : null,
        samples,
      };
    },
  };
}
