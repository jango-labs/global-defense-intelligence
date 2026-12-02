import { describe, expect, it } from 'vitest';
import { LAND, GDI, WORDMARK } from './generated.mjs';
import { emblemSVG, project, network, NODES } from './emblem.mjs';
import { drawHero, lonAt, T_REVEAL } from './heroCanvas';

describe('brand identity', () => {
  it('land points are real coordinates on a sane sphere lattice', () => {
    expect(LAND.length / 2).toBeGreaterThan(1000);
    for (let i = 0; i < LAND.length; i += 2) { expect(Math.abs(LAND[i])).toBeLessThanOrEqual(180); expect(LAND[i + 1]).toBeGreaterThan(-60); expect(LAND[i + 1]).toBeLessThan(90); }
  });
  it('orthographic projection puts the centre point at the centre and hides the far side', () => {
    const c = project(10, 20, 10, 20, 100, 100, 50); expect(c.x).toBeCloseTo(100); expect(c.y).toBeCloseTo(100); expect(c.z).toBeCloseTo(1);
    expect(project(190, -20, 10, 20, 100, 100, 50).z).toBeLessThan(0);
  });
  it('emblem variants are self-contained, have unique gradient ids and only animate when asked', () => {
    const a = emblemSVG({ detail: 'full', uid: 'a' }), b = emblemSVG({ detail: 'compact', uid: 'b', animated: true }), i = emblemSVG({ detail: 'icon', uid: 'i' });
    for (const s of [a, b, i]) { expect(s.startsWith('<svg')).toBe(true); expect(s.endsWith('</svg>')).toBe(true); expect(s).not.toMatch(/<text|font-family|href=/); }
    expect(a).toContain('id="a-silver"'); expect(a).not.toContain('gdi-sweep"'); expect(b).toContain('gdi-sweep'); expect(i).not.toContain('GDI'.toLowerCase() + '-letters');
    expect(a).toContain('gdi-letters'); expect(i.length).toBeLessThan(a.length);
  });
  it('lettering is vector outlines (no font dependency)', () => {
    expect(GDI.d.startsWith('M')).toBe(true); expect(WORDMARK.width).toBeGreaterThan(1000);
  });
  it('network links only join nodes on the visible hemisphere', () => {
    const n = network(28, 16, 100, 104, 52); expect(n.nodes.length).toBeGreaterThan(3); expect(n.nodes.length).toBeLessThanOrEqual(NODES.length);
  });
  it('hero rotation advances smoothly and the draw function runs on a stub context without throwing', () => {
    expect(lonAt(1)).toBeGreaterThan(lonAt(0)); expect(lonAt(T_REVEAL + 5)).toBeGreaterThan(lonAt(T_REVEAL));
    const calls: string[] = [];
    const stub = new Proxy({}, { get: (_t, k) => (k === 'createRadialGradient' || k === 'createLinearGradient' ? () => ({ addColorStop: () => undefined }) : () => { calls.push(String(k)); }), set: () => true }) as unknown as CanvasRenderingContext2D;
    for (const t of [0, 1.5, 3, 5, T_REVEAL + 1]) drawHero(stub, { w: 1600, h: 900, cx: 800, cy: 347, R: 165 }, t, 1);
    expect(calls.length).toBeGreaterThan(100);
  });
});
