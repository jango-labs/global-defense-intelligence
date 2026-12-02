// Cinematic reveal drawn with one 2D canvas (no second WebGL pipeline): ~1,400 real land points on an orthographic sphere, orbital rings, radar, intelligence nodes.
// Pure function of time, so the same code renders the live animation, the idle loop and the frozen poster frame.
import { LAND } from './generated.mjs';
import { NODES, LINKS, project } from './emblem.mjs';

export interface Layout { w: number; h: number; cx: number; cy: number; R: number }
export const T_REVEAL = 6.4;           // seconds until the reveal has settled into idle
const rad = Math.PI / 180;
const c01 = (x: number) => Math.min(1, Math.max(0, x));
const seg = (t: number, a: number, b: number) => c01((t - a) / (b - a));
const out = (x: number) => 1 - Math.pow(1 - x, 3);
const inOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);

// Precomputed per point: lon (rad), sin/cos lat.
const N = LAND.length / 2;
const LON = new Float32Array(N), SIN = new Float32Array(N), COS = new Float32Array(N);
for (let i = 0; i < N; i++) { LON[i] = LAND[2 * i] * rad; const la = LAND[2 * i + 1] * rad; SIN[i] = Math.sin(la); COS[i] = Math.cos(la); }

export function lonAt(t: number): number { return 8 + 3.4 * t + 16 * (1 - Math.exp(-t / 2.2)); }

export function drawHero(ctx: CanvasRenderingContext2D, L: Layout, t: number, pxScale: number) {
  const { cx, cy, R } = L, lat0 = 17, lon0 = lonAt(t), sl0 = Math.sin(lat0 * rad), cl0 = Math.cos(lat0 * rad), l0 = lon0 * rad;
  ctx.setTransform(pxScale, 0, 0, pxScale, 0, 0);
  ctx.clearRect(0, 0, L.w, L.h);
  const radarA = out(seg(t, 0, 1.4)), globeA = out(seg(t, 0.9, 2.4)), orbitA = seg(t, 2.0, 3.6), tilt = -23 * rad;

  // ---- radar: rings, ticks, expanding pulse, sweep (restrained olive) ----
  ctx.save(); ctx.translate(cx, cy);
  ctx.lineWidth = 1;
  for (const [k, a, dash] of [[1.32, 0.2, false], [1.55, 0.13, true], [1.8, 0.09, false]] as const) {
    ctx.strokeStyle = `rgba(155,173,110,${a * radarA})`; ctx.setLineDash(dash ? [2, 7] : []); ctx.beginPath(); ctx.arc(0, 0, R * k, 0, 6.2832); ctx.stroke();
  }
  ctx.setLineDash([]);
  ctx.strokeStyle = `rgba(205,213,221,${0.22 * radarA})`; ctx.beginPath();
  for (let i = 0; i < 120; i++) { const a = (i / 120) * 6.2832, r0 = R * 1.32, r1 = r0 + (i % 5 === 0 ? 11 : 5); ctx.moveTo(r0 * Math.cos(a), r0 * Math.sin(a)); ctx.lineTo(r1 * Math.cos(a), r1 * Math.sin(a)); }
  ctx.stroke();
  const pulse = seg(t, 0.15, 2.3); if (pulse > 0 && pulse < 1) { ctx.strokeStyle = `rgba(155,173,110,${0.45 * (1 - pulse)})`; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(0, 0, R * (0.4 + 1.5 * out(pulse)), 0, 6.2832); ctx.stroke(); }
  const sw = (t * 1.05) % 6.2832, sr = R * 1.55, g = ctx.createLinearGradient(sr * Math.cos(sw - 0.7), sr * Math.sin(sw - 0.7), sr * Math.cos(sw), sr * Math.sin(sw));
  g.addColorStop(0, 'rgba(155,173,110,0)'); g.addColorStop(1, `rgba(155,173,110,${0.14 * radarA})`);
  ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, sr, sw - 0.7, sw); ctx.closePath(); ctx.fill();
  ctx.strokeStyle = `rgba(190,210,140,${0.55 * radarA})`; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(sr * Math.cos(sw), sr * Math.sin(sw)); ctx.stroke();
  ctx.restore();

  // ---- orbit helper: rx = 1.62 R, ry = 0.44 R, rotated; back half before the globe, front half after ----
  const rx = R * 1.62, ry = R * 0.44;
  const orbitPt = (th: number) => { const x = rx * Math.cos(th), y = ry * Math.sin(th); return [cx + x * Math.cos(tilt) - y * Math.sin(tilt), cy + x * Math.sin(tilt) + y * Math.cos(tilt)]; };
  const arc = (a: number, b: number) => { ctx.beginPath(); for (let k = 0; k <= 48; k++) { const [x, y] = orbitPt(a + ((b - a) * k) / 48); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); } ctx.stroke(); };
  const orbits = (front: boolean) => {
    if (orbitA <= 0) return;
    const [a, b] = front ? [0, Math.PI] : [Math.PI, 2 * Math.PI];
    ctx.lineWidth = 1.6; ctx.strokeStyle = `rgba(205,213,221,${(front ? 0.85 : 0.35) * orbitA})`;
    const end = a + (b - a) * Math.min(1, orbitA * 1.6); arc(a, end);
    // satellites
    for (const [ph, sp] of [[0.4, 0.33], [3.6, -0.21]] as const) {
      const th = ph + sp * t, s = Math.sin(th); if ((s > 0) !== front) continue;
      const [x, y] = orbitPt(th), vis = seg(t, 3.0, 3.8); if (vis <= 0) continue;
      ctx.save(); ctx.translate(x, y); ctx.rotate(tilt); ctx.globalAlpha = vis;
      ctx.fillStyle = '#d3dae1'; ctx.fillRect(-5, -3, 10, 6); ctx.fillStyle = '#9bad6e'; ctx.fillRect(-15, -1.4, 9, 2.8); ctx.fillRect(6, -1.4, 9, 2.8); ctx.restore();
    }
  };
  orbits(false);

  // ---- globe ----
  if (globeA > 0) {
    ctx.save(); ctx.globalAlpha = globeA;
    const sg = ctx.createRadialGradient(cx - R * 0.34, cy - R * 0.4, R * 0.1, cx, cy, R);
    sg.addColorStop(0, '#53636f'); sg.addColorStop(0.5, '#1d2630'); sg.addColorStop(1, '#06090d');
    ctx.fillStyle = sg; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.fill();
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.clip();
    // graticule
    ctx.strokeStyle = 'rgba(205,213,221,0.12)'; ctx.lineWidth = 0.8;
    for (const la of [-60, -30, 0, 30, 60]) { ctx.beginPath(); let pen = false; for (let lo = -180; lo <= 180; lo += 6) { const p = project(lo, la, lon0, lat0, cx, cy, R); if (p.z > 0) { pen ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); pen = true; } else pen = false; } ctx.stroke(); }
    for (let lo = -180; lo < 180; lo += 30) { ctx.beginPath(); let pen = false; for (let la = -85; la <= 85; la += 5) { const p = project(lo, la, lon0, lat0, cx, cy, R); if (p.z > 0) { pen ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); pen = true; } else pen = false; } ctx.stroke(); }
    // land dots, three depth tiers
    const tiers: number[][] = [[], [], []];
    for (let i = 0; i < N; i++) {
      const dl = LON[i] - l0, cdl = Math.cos(dl), z = sl0 * SIN[i] + cl0 * COS[i] * cdl;
      if (z <= 0.02) continue;
      const x = cx + R * COS[i] * Math.sin(dl), y = cy - R * (cl0 * SIN[i] - sl0 * COS[i] * cdl);
      tiers[z > 0.6 ? 2 : z > 0.25 ? 1 : 0].push(x, y);
    }
    const dotR = Math.max(1.5, R * 0.0092);
    [[0.35, 0.7], [0.65, 0.85], [0.95, 1]].forEach(([al, sc], k) => {
      ctx.fillStyle = `rgba(214,222,230,${al})`; ctx.beginPath(); const p = tiers[k];
      for (let j = 0; j < p.length; j += 2) { ctx.moveTo(p[j] + dotR * sc, p[j + 1]); ctx.arc(p[j], p[j + 1], dotR * sc, 0, 6.2832); }
      ctx.fill();
    });
    // limb glow
    const lg = ctx.createRadialGradient(cx, cy, R * 0.78, cx, cy, R); lg.addColorStop(0, 'rgba(155,173,110,0)'); lg.addColorStop(1, 'rgba(155,173,110,0.38)');
    ctx.fillStyle = lg; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.fill();
    // metallic light sweep (a single soft diagonal band crossing once)
    const sp = seg(t, 1.0, 2.9);
    if (sp > 0 && sp < 1) {
      const x = cx - R * 1.4 + 2.8 * R * inOut(sp), bw = R * 0.5, bg = ctx.createLinearGradient(x - bw, cy - R, x + bw, cy + R);
      bg.addColorStop(0, 'rgba(255,255,255,0)'); bg.addColorStop(0.5, `rgba(235,242,250,${0.34 * Math.sin(Math.PI * sp)})`); bg.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = bg; ctx.fillRect(cx - R, cy - R, 2 * R, 2 * R);
    }
    ctx.restore();
    const rg = ctx.createLinearGradient(cx - R, cy - R, cx + R, cy + R); rg.addColorStop(0, '#eef2f6'); rg.addColorStop(0.5, '#7d8791'); rg.addColorStop(1, '#c3cbd3');
    ctx.strokeStyle = rg; ctx.lineWidth = Math.max(2, R * 0.022); ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.stroke();

    // ---- intelligence network (red, restrained): links draw progressively, nodes pop in staggered ----
    const P = NODES.map(([lo, la]) => project(lo, la, lon0, lat0, cx, cy, R));
    const nodeT = (i: number) => seg(t, 3.5 + i * 0.16, 4.2 + i * 0.16);
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, R * 1.08, 0, 6.2832); ctx.clip();
    LINKS.forEach(([a, b], k) => {
      const A = P[a], B = P[b]; if (A.z < 0.1 || B.z < 0.1) return;
      const pr = Math.min(nodeT(a), nodeT(b)) * seg(t, 3.9 + k * 0.1, 5.0 + k * 0.1); if (pr <= 0) return;
      const mx = (A.x + B.x) / 2, my = (A.y + B.y) / 2, dx = mx - cx, dy = my - cy, d = Math.hypot(dx, dy) || 1, qx = mx + (dx / d) * R * 0.16, qy = my + (dy / d) * R * 0.16;
      ctx.strokeStyle = `rgba(229,50,45,${0.6 * Math.min(A.z, B.z) ** 0.3})`; ctx.lineWidth = Math.max(1.2, R * 0.007); ctx.beginPath();
      for (let s = 0; s <= 24; s++) { const u = (s / 24) * pr, x = (1 - u) * (1 - u) * A.x + 2 * (1 - u) * u * qx + u * u * B.x, y = (1 - u) * (1 - u) * A.y + 2 * (1 - u) * u * qy + u * u * B.y; s ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
      ctx.stroke();
    });
    P.forEach((p, i) => {
      if (p.z < 0.1) return; const a = out(nodeT(i)); if (a <= 0) return;
      const ph = 0.5 + 0.5 * Math.sin(t * 2.1 + i * 1.7), gr = R * (0.042 + 0.016 * ph) * (0.6 + 0.4 * a);
      const g2 = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, gr * 2); g2.addColorStop(0, `rgba(229,50,45,${0.8 * a})`); g2.addColorStop(1, 'rgba(229,50,45,0)');
      ctx.fillStyle = g2; ctx.beginPath(); ctx.arc(p.x, p.y, gr * 2, 0, 6.2832); ctx.fill();
      ctx.fillStyle = `rgba(240,70,62,${a})`; ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(2.2, R * 0.016) * a, 0, 6.2832); ctx.fill();
    });
    ctx.restore(); ctx.restore();
  }
  orbits(true);
}
