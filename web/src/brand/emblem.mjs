// GDI identity: neutral, international emblem (shield, metallic earth with real continents, orbital tracking, radar, restrained red intelligence nodes).
// Pure string generators shared by the app (header mark, splash) and by scripts/build-brand.mjs (SVG/PNG assets), so every asset is one design.
// No flags, national insignia or country-specific symbols. Lettering is vector outlines (generated.mjs); there is no font dependency.
import { LAND, GDI, CAP } from './generated.mjs';

export const PALETTE = { graphite: '#0a0e13', gunmetal: '#222a33', steel: '#3a4651', olive: '#6f7f47', oliveLight: '#9bad6e', silver: '#cdd5dd', silverHi: '#f4f7fa', red: '#e5322d' };
export const VIEW = { w: 200, h: 240, cx: 100, cy: 104, r: 52 };
export const SHIELD = 'M100 4 L182 30 V124 Q182 188 100 236 Q18 188 18 124 V30 Z';
export const SHIELD_INNER = 'M100 12 L174 35 V123 Q174 181 100 226 Q26 181 26 123 V35 Z';

// Real places spread over every inhabited continent (lon, lat); the connections are illustrative network links, not claims about any relationship.
export const NODES = [[8, 48], [31, 30], [77, 28], [20, -34], [3, 6], [37, -1], [-58, -34], [-99, 19], [139, 36], [151, -34], [-74, 40], [114, 22]];
export const LINKS = [[0, 1], [1, 2], [1, 5], [0, 4], [4, 3], [5, 3], [2, 11], [11, 8], [8, 9], [6, 4], [7, 10], [10, 0]];

const rad = Math.PI / 180;
/** Orthographic projection. Returns {x, y, z} with z = depth (>0 is the visible hemisphere). */
export function project(lon, lat, lon0, lat0, cx, cy, r) {
  const l = (lon - lon0) * rad, p = lat * rad, p0 = lat0 * rad;
  const z = Math.sin(p0) * Math.sin(p) + Math.cos(p0) * Math.cos(p) * Math.cos(l);
  return { x: cx + r * Math.cos(p) * Math.sin(l), y: cy - r * (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(l)), z };
}
const f = (n) => Math.round(n * 100) / 100;

/** Land as three depth tiers (rim dots dimmer), each one <path> of zero-length round-capped segments = dots. */
function landPaths(lon0, lat0, cx, cy, r, stride, dot) {   // solid stroke colour: a gradient on zero-length segments has no bounding box and would not render
  const t = [[], [], []];
  for (let i = 0; i < LAND.length; i += 2 * stride) {
    const p = project(LAND[i], LAND[i + 1], lon0, lat0, cx, cy, r);
    if (p.z <= 0.02) continue;
    t[p.z > 0.6 ? 2 : p.z > 0.25 ? 1 : 0].push(`M${f(p.x)} ${f(p.y)}h0`);
  }
  const op = [0.35, 0.65, 0.95], w = [dot * 0.7, dot * 0.85, dot];
  return t.map((d, k) => `<path d="${d.join('')}" stroke="#d6dee6" stroke-width="${f(w[k])}" stroke-linecap="round" opacity="${op[k]}" fill="none"/>`).join('');
}

export function defs(u) {
  return `<defs>
<linearGradient id="${u}silver" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6f9fc"/><stop offset=".42" stop-color="#aeb7c1"/><stop offset=".55" stop-color="#6b747e"/><stop offset="1" stop-color="#d3dae1"/></linearGradient>
<linearGradient id="${u}rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#eef2f6"/><stop offset=".5" stop-color="#7d8791"/><stop offset="1" stop-color="#c3cbd3"/></linearGradient>
<linearGradient id="${u}gun" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2d3640"/><stop offset="1" stop-color="#0d1217"/></linearGradient>
<radialGradient id="${u}field" cx=".5" cy=".42" r=".7"><stop offset="0" stop-color="#1c2530"/><stop offset="1" stop-color="#070a0e"/></radialGradient>
<radialGradient id="${u}sphere" cx=".34" cy=".28" r=".85"><stop offset="0" stop-color="#4b5a68"/><stop offset=".55" stop-color="#1c252e"/><stop offset="1" stop-color="#070b10"/></radialGradient>
<radialGradient id="${u}limb" cx=".5" cy=".5" r=".5"><stop offset=".82" stop-color="#9bad6e" stop-opacity="0"/><stop offset="1" stop-color="#9bad6e" stop-opacity=".35"/></radialGradient>
<radialGradient id="${u}glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#e5322d" stop-opacity=".9"/><stop offset=".4" stop-color="#e5322d" stop-opacity=".25"/><stop offset="1" stop-color="#e5322d" stop-opacity="0"/></radialGradient>
<linearGradient id="${u}sweep" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9bad6e" stop-opacity="0"/><stop offset="1" stop-color="#9bad6e" stop-opacity=".5"/></linearGradient>
</defs>`;
}

function ticks(cx, cy, r1, r2, n, major = 6) {
  let d = '';
  for (let i = 0; i < n; i++) { const a = (i / n) * 2 * Math.PI, r = i % major === 0 ? r1 - 2 : r1; d += `M${f(cx + r * Math.cos(a))} ${f(cy + r * Math.sin(a))}L${f(cx + r2 * Math.cos(a))} ${f(cy + r2 * Math.sin(a))}`; }
  return d;
}
function link(a, b, cx, cy, lift) {
  const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dx = mx - cx, dy = my - cy, d = Math.hypot(dx, dy) || 1;
  return `M${f(a.x)} ${f(a.y)}Q${f(mx + (dx / d) * lift)} ${f(my + (dy / d) * lift)} ${f(b.x)} ${f(b.y)}`;
}
/** Network of red intelligence nodes (visible hemisphere only) as {links path, nodes [{x,y}]}. */
export function network(lon0, lat0, cx, cy, r, lift = 7) {
  const P = NODES.map(([lo, la]) => project(lo, la, lon0, lat0, cx, cy, r));
  const links = LINKS.filter(([a, b]) => P[a].z > 0.12 && P[b].z > 0.12).map(([a, b]) => link(P[a], P[b], cx, cy, lift)).join('');
  return { links, nodes: P.filter((p) => p.z > 0.12).map((p) => ({ x: f(p.x), y: f(p.y) })) };
}

/** GDI lettering inside a plate; returns markup in the emblem's coordinate space. */
export function plate(u, cx = 100, y = 172, w = 98, h = 40) {
  const chamfer = 7, x0 = cx - w / 2, x1 = cx + w / 2;
  const d = `M${x0 + chamfer} ${y}H${x1 - chamfer}L${x1} ${y + chamfer}V${y + h - chamfer}L${x1 - chamfer} ${y + h}H${x0 + chamfer}L${x0} ${y + h - chamfer}V${y + chamfer}Z`;
  const size = (h * 0.56) / CAP, s = size / 100, tw = GDI.width * s, base = y + h / 2 + (CAP * size) / 2;
  return `<path d="${d}" fill="url(#${u}gun)" stroke="url(#${u}rim)" stroke-width="1.8"/>
<path d="M${x0 + 4} ${y + 3.5}H${x1 - 4}" stroke="#fff" stroke-opacity=".16" stroke-width=".8"/>
<path class="gdi-letters" transform="translate(${f(cx - tw / 2)} ${f(base)}) scale(${f(s)})" d="${GDI.d}" fill="url(#${u}silver)"/>`;
}

/**
 * @param {{detail?: 'full'|'compact'|'icon', animated?: boolean, uid?: string, lon0?: number, lat0?: number, bare?: boolean}} o
 * detail: full = print/hero asset; compact = header (fewer dots, heavier strokes); icon = favicon/app icon (no lettering).
 */
export function emblemSVG(o = {}) {
  const { detail = 'full', animated = false, uid = 'g', lon0 = 28, lat0 = 16, bare = false } = o;
  const u = uid + '-', { cx, cy, r } = VIEW, icon = detail === 'icon', compact = detail === 'compact';
  const net = network(lon0, lat0, cx, cy, r, 7);
  const nodes = (icon ? net.nodes.slice(0, 2) : compact ? net.nodes.slice(0, 5) : net.nodes);
  const ring = (rr, op, dash = '') => `<circle cx="${cx}" cy="${cy}" r="${rr}" fill="none" stroke="url(#${u}silver)" stroke-width="${icon ? 1.4 : 0.6}" opacity="${op}" ${dash ? `stroke-dasharray="${dash}"` : ''}/>`;
  const grid = icon ? '' : `<g fill="none" stroke="#cdd5dd" stroke-width=".35" opacity=".22">${[-40, 0, 40].map((la) => { const p = Math.sin(la * rad); return `<ellipse cx="${cx}" cy="${f(cy - r * p * Math.cos(lat0 * rad) * 0 - r * Math.sin(la * rad) * Math.cos(lat0 * rad))}" rx="${f(r * Math.cos(la * rad))}" ry="${f(r * Math.cos(la * rad) * Math.sin(lat0 * rad))}"/>`; }).join('')}${[0, 60, 120].map((a) => `<ellipse cx="${cx}" cy="${cy}" rx="${f(r * Math.abs(Math.cos((a + lon0) * rad)))}" ry="${r}"/>`).join('')}</g>`;
  const sat = (a) => `<g transform="rotate(${a} ${cx} ${cy})"><g transform="translate(${cx + 82} ${cy})"><rect x="-2.4" y="-1.4" width="4.8" height="2.8" fill="url(#${u}silver)"/><rect x="-6.2" y="-.6" width="3" height="1.2" fill="#9bad6e"/><rect x="3.2" y="-.6" width="3" height="1.2" fill="#9bad6e"/></g></g>`;
  const orbit = icon ? '' : `<g transform="rotate(-23 ${cx} ${cy})"><g transform="translate(${cx} ${cy}) scale(1 .27) translate(${-cx} ${-cy})">
<circle cx="${cx}" cy="${cy}" r="82" fill="none" stroke="url(#${u}silver)" stroke-width="${compact ? 1.5 : 1.1}" opacity=".75"/>
${compact ? '' : `<circle cx="${cx}" cy="${cy}" r="90" fill="none" stroke="#9bad6e" stroke-width=".7" stroke-dasharray="2 4" opacity=".55"/>`}
<g class="${animated ? 'gdi-orbit' : ''}">${sat(200)}${compact ? '' : sat(20)}</g></g></g>`;
  const radar = icon ? '' : `<g>${ring(68, 0.28, '1 3')}${ring(76, 0.2)}<path d="${ticks(cx, cy, 70, 74, 72)}" stroke="#cdd5dd" stroke-width=".45" opacity=".35"/>
<g class="${animated ? 'gdi-sweep' : ''}"><path d="M${cx} ${cy}L${cx + 76} ${cy}A76 76 0 0 0 ${f(cx + 76 * Math.cos(-0.7))} ${f(cy + 76 * Math.sin(-0.7))}Z" fill="url(#${u}sweep)"/><path d="M${cx} ${cy}L${cx + 76} ${cy}" stroke="#9bad6e" stroke-width=".7" opacity=".8"/></g></g>`;
  const netMarkup = `${icon ? '' : `<path d="${net.links}" fill="none" stroke="${PALETTE.red}" stroke-width="${compact ? 1 : 0.65}" opacity=".75"/>`}${nodes.map((n, i) => `<g class="${animated ? 'gdi-node' : ''}" style="${animated ? `animation-delay:${(i * 0.55).toFixed(2)}s` : ''}"><circle cx="${n.x}" cy="${n.y}" r="${icon ? 9 : compact ? 6 : 5.5}" fill="url(#${u}glow)"/><circle cx="${n.x}" cy="${n.y}" r="${icon ? 3.2 : compact ? 2.2 : 1.7}" fill="${PALETTE.red}"/></g>`).join('')}`;
  const body = `${defs(u)}
<path d="${SHIELD}" fill="url(#${u}gun)" stroke="url(#${u}rim)" stroke-width="${icon ? 7 : 4.2}" stroke-linejoin="miter"/>
<path d="${SHIELD_INNER}" fill="url(#${u}field)" stroke="${PALETTE.olive}" stroke-width="${icon ? 2 : 1.1}"/>
${radar}
<circle cx="${cx}" cy="${cy}" r="${r}" fill="url(#${u}sphere)"/>${grid}
${landPaths(lon0, lat0, cx, cy, r - 0.6, compact ? 7 : icon ? 99999 : 1, compact ? 1.5 : 1.05)}
<circle cx="${cx}" cy="${cy}" r="${r}" fill="url(#${u}limb)"/><circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="url(#${u}rim)" stroke-width="${icon ? 3 : 1.2}"/>
${netMarkup}${orbit}
${icon ? '' : plate(u)}
${icon ? '' : `<g fill="${PALETTE.olive}">${[88, 100, 112].map((x) => `<path d="M${x} 222l2.6 2.6L${x} 227.2l-2.6-2.6z"/>`).join('')}</g>`}`;
  if (bare) return body;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${VIEW.w} ${VIEW.h}" role="img" aria-label="Global Defense Intelligence emblem">${body}</svg>`;
}

/** Pieces for the hero stage: the static shield (drawn under the live canvas globe) and the GDI plate (revealed last). Same geometry as emblemSVG. */
export function frameParts(uid) {
  const u = uid + '-';
  return {
    shield: `${defs(u)}<path d="${SHIELD}" fill="url(#${u}gun)" stroke="url(#${u}rim)" stroke-width="4.2" stroke-linejoin="miter"/><path d="${SHIELD_INNER}" fill="url(#${u}field)" stroke="${PALETTE.olive}" stroke-width="1.1"/>`,
    lower: `${plate(u)}<g fill="${PALETTE.olive}">${[88, 100, 112].map((x) => `<path d="M${x} 222l2.6 2.6L${x} 227.2l-2.6-2.6z"/>`).join('')}</g>`,
  };
}
