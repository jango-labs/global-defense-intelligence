// 2D fallback used when WebGL is unavailable: same countries, same news colouring, click to select.
import { useMemo } from 'react';
import { geoNaturalEarth1, geoPath } from 'd3-geo';
import type { GeoBundle } from './geo';

export function FlatMap(p: { geo: GeoBundle; state: Uint8Array; selIdx: number; hoverIdx: number; volumeMode: boolean; onHover: (i: number, x: number, y: number) => void; onSelect: (i: number | null) => void }) {
  const W = 1000, H = 520;
  const path = useMemo(() => geoPath(geoNaturalEarth1().fitSize([W, H], { type: 'Sphere' })), []);
  const d = useMemo(() => p.geo.features.map((f) => path(f) ?? ''), [p.geo, path]);
  const fill = (i: number) => {
    const fresh = p.state[i * 4], vol = p.state[i * 4 + 1] / 255;
    if (p.volumeMode) return vol > 0 ? `rgb(${Math.round(18 + 140 * vol)},${Math.round(42 + 60 * vol)},${Math.round(115 + 140 * vol)})` : '#0b1532';
    return fresh === 2 ? '#8452ff' : fresh === 1 ? '#1f4fd0' : '#0b1532';
  };
  return (
    <div className="absolute inset-0 flex items-center justify-center p-4 pt-24" style={{ zIndex: 1 }}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[1100px]" role="img" aria-label="World map of defense news coverage (2D fallback)" onMouseLeave={() => p.onHover(-1, 0, 0)}>
        <path d={path({ type: 'Sphere' }) ?? ''} fill="#041022" stroke="#2a4a9a" strokeWidth={0.8} onClick={() => p.onSelect(null)} />
        {d.map((dd, i) => (
          <path key={i} d={dd} fill={fill(i)} stroke={i === p.selIdx ? '#f5c451' : i === p.hoverIdx ? '#3ee8ff' : '#5d8bff'} strokeWidth={i === p.selIdx || i === p.hoverIdx ? 1.4 : 0.35} strokeOpacity={0.9}
            style={{ cursor: 'pointer' }} onMouseMove={(e) => p.onHover(i, e.clientX, e.clientY)} onClick={() => p.onSelect(i)} />
        ))}
      </svg>
    </div>
  );
}

export function webglAvailable(): boolean {
  if (new URLSearchParams(location.search).has('nogl')) return false;
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; }
}
