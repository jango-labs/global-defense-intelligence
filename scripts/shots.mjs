// Browser screenshots of the running app at desktop, tablet and mobile sizes (real GPU via ANGLE/Metal).
// Usage: node scripts/shots.mjs <baseUrl> <outDir> [--select=France] [--hover=Germany]
import { chromium } from '../web/node_modules/playwright-core/index.mjs';
import { mkdirSync } from 'node:fs';

const [base = 'http://127.0.0.1:5180', out = 'docs/screenshots'] = process.argv.slice(2).filter((a) => !a.startsWith('--'));
const opt = Object.fromEntries(process.argv.filter((a) => a.startsWith('--')).map((a) => a.slice(2).split('=')));
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] });
const sizes = [
  { name: 'desktop', width: 1672, height: 941, dpr: 1 },
  { name: 'tablet', width: 1024, height: 1366, dpr: 1, touch: true },
  { name: 'mobile', width: 390, height: 844, dpr: 2, touch: true },
];
const errors = [];
for (const s of sizes) {
  const ctx = await browser.newContext({ viewport: { width: s.width, height: s.height }, deviceScaleFactor: s.dpr, hasTouch: !!s.touch, isMobile: s.name === 'mobile' });
  const page = await ctx.newPage();
  page.on('console', (m) => { if (m.type() === 'error' && !/502|Failed to load resource/.test(m.text())) errors.push(`${s.name}: ${m.text()}`); });
  page.on('pageerror', (e) => errors.push(`${s.name}: ${e.message}`));
  await page.goto(base, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => (window).__gdi, null, { timeout: 30000 });
  await page.waitForTimeout(3500);
  await page.screenshot({ path: `${out}/${s.name}-idle.png` });
  if (opt.select) {
    const idx = await page.evaluate(async (n) => (await (await fetch('/geo/countries.json')).json()).find((c) => c.name === n).idx, opt.select);
    await page.evaluate((i) => (window).__gdiSelect(i), idx);
    await page.waitForTimeout(2600);
    if (opt.hover && s.name === 'desktop') {
      const pt = await page.evaluate((n) => (window).__gdiProject?.(n), opt.hover);
      if (pt) { await page.mouse.move(pt.x, pt.y); await page.waitForTimeout(500); }
    }
    await page.screenshot({ path: `${out}/${s.name}-selected.png` });
  }
  await ctx.close();
}
await browser.close();
console.log(errors.length ? 'console errors:\n' + errors.join('\n') : 'no console errors (502s from the absent backend excluded)');
