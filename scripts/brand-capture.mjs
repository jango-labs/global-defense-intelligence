// Captures the opening sequence at set times (desktop, tablet, phone), the frozen 4K poster, and measures rendering cost of the live animation.
import { chromium } from '../web/node_modules/playwright-core/index.mjs';
import { mkdirSync, writeFileSync } from 'node:fs';
const base = process.argv[2] ?? 'http://127.0.0.1:8880', out = process.argv[3] ?? 'docs/screenshots/brand'; mkdirSync(out, { recursive: true });
const b = await chromium.launch({ args: ['--use-angle=metal', '--enable-gpu-rasterization'] });
const VP = { desktop: [1672, 941], tablet: [820, 1180], phone: [390, 844] };
const res = {};
for (const [name, [w, h]] of Object.entries(VP)) {
  const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 }); const p = await ctx.newPage();
  const errs = []; p.on('console', (m) => m.type() === 'error' && errs.push(m.text())); p.on('pageerror', (e) => errs.push(String(e)));
  await p.goto(`${base}/?brand=hero`); const t0 = Date.now();
  await p.evaluate(() => { window.__f = []; let l = performance.now(); const f = (n) => { window.__f.push(n - l); l = n; requestAnimationFrame(f); }; requestAnimationFrame(f); });
  for (const t of [0.8, 2.0, 3.4, 4.6, 5.6, 7.5]) { await p.waitForTimeout(Math.max(0, t * 1000 - (Date.now() - t0))); await p.screenshot({ path: `${out}/seq-${name}-${String(t).replace('.', '_')}s.png` }); }
  const ft = await p.evaluate(() => { const a = window.__f.slice(5).sort((x, y) => x - y); const n = a.length; return { frames: n, median: a[n >> 1], p95: a[Math.floor(n * 0.95)], max: a[n - 1], long: a.filter((x) => x > 50).length }; });
  res[name] = { frameMs: ft, errors: errs.slice(0, 3) }; await ctx.close();
}
// frozen 4K poster
{ const ctx = await b.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 }); const p = await ctx.newPage(); await p.goto(`${base}/?brand=hero&freeze=1`); await p.waitForTimeout(1200);
  await p.screenshot({ path: `${out}/hero-poster-4k.jpg`, type: 'jpeg', quality: 88 }); await ctx.close(); }
writeFileSync(`${out}/capture-metrics.json`, JSON.stringify(res, null, 1)); console.log(JSON.stringify(res));
await b.close();
