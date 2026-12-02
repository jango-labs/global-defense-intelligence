import { useEffect, useMemo, useRef, useState } from 'react';
import { frameParts, VIEW } from './emblem.mjs';
import { WORDMARK, WORDMARK_1, WORDMARK_2 } from './generated.mjs';
import { drawHero, T_REVEAL, type Layout } from './heroCanvas';

/** Composition for the stage; chosen from the available aspect ratio (landscape for desktop/tablet, portrait for phones). */
function layoutFor(portrait: boolean) {
  if (portrait) { const k = 3.3, ox = 450 - 100 * k, oy = 27; return { w: 900, h: 1260, k, ox, oy, cx: 450, cy: oy + VIEW.cy * k, R: VIEW.r * k, portrait }; }
  const k = 3.17, ox = 800 - 100 * k, oy = 17; return { w: 1600, h: 900, k, ox, oy, cx: 800, cy: oy + VIEW.cy * k, R: VIEW.r * k, portrait };
}
const MAX_CANVAS_PX = 2800 * 1600;   // cap backing-store area: 4K displays are scaled up by the browser instead of paying for 8 M-pixel fills every frame

export function BrandHero({ freeze = false, onDone, fps = 30 }: { freeze?: boolean; onDone?: () => void; fps?: number }) {
  const wrap = useRef<HTMLDivElement>(null), cv = useRef<HTMLCanvasElement>(null);
  const [portrait, setPortrait] = useState(() => typeof window !== 'undefined' && window.innerWidth / window.innerHeight < 0.95);
  const L = useMemo(() => layoutFor(portrait), [portrait]);
  const parts = useMemo(() => frameParts('hero'), []);

  useEffect(() => {
    const onR = () => setPortrait(window.innerWidth / window.innerHeight < 0.95);
    window.addEventListener('resize', onR); return () => window.removeEventListener('resize', onR);
  }, []);

  useEffect(() => {
    const canvas = cv.current, el = wrap.current; if (!canvas || !el) return;
    const ctx = canvas.getContext('2d', { alpha: true }); if (!ctx) return;
    const lay: Layout = { w: L.w, h: L.h, cx: L.cx, cy: L.cy, R: L.R };
    let raf = 0, t0 = performance.now(), visible = true, hidden = document.hidden, last = 0, done = false, scale = 1;
    const fit = () => {
      const r = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 2);
      let w = Math.max(2, Math.round(r.width * dpr)), h = Math.max(2, Math.round(r.height * dpr));
      const s = Math.min(1, Math.sqrt(MAX_CANVAS_PX / (w * h))); w = Math.round(w * s); h = Math.round(h * s);
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      scale = w / L.w;
    };
    fit();
    const frame = (now: number) => {
      raf = 0;
      if (!visible || hidden) return;                                   // paused: nothing is scheduled until visible again
      const t = freeze ? T_REVEAL + 0.6 : (now - t0) / 1000;
      const minGap = t > T_REVEAL ? 1000 / 24 : 1000 / fps;            // idle drops to 24 fps
      if (now - last >= minGap - 1) { last = now; drawHero(ctx, lay, t, scale); }
      if (!done && t >= T_REVEAL) { done = true; onDone?.(); }
      if (!freeze) raf = requestAnimationFrame(frame);
    };
    const kick = () => { if (!raf && visible && !hidden) { raf = requestAnimationFrame((n) => { t0 = freeze ? t0 : t0 + (n - last > 500 && last ? n - last : 0); frame(n); }); } };
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) kick(); }, { threshold: 0 }); io.observe(el);
    const vis = () => { hidden = document.hidden; if (!hidden) kick(); }; document.addEventListener('visibilitychange', vis);
    const ro = new ResizeObserver(() => { fit(); if (freeze) { drawHero(ctx, lay, T_REVEAL + 0.6, scale); } }); ro.observe(canvas);
    kick();
    return () => { cancelAnimationFrame(raf); io.disconnect(); ro.disconnect(); document.removeEventListener('visibilitychange', vis); };
  }, [L, freeze, fps, onDone]);

  const sWord = portrait ? 0 : 900 / WORDMARK.width;
  const word = portrait
    ? (<><g transform={`translate(${450 - (WORDMARK_1.width * 0.8) / 2} 960) scale(.8)`}><path d={WORDMARK_1.d} fill="url(#hero-silver)" /></g><g transform={`translate(${450 - (WORDMARK_2.width * 0.8) / 2} 1052) scale(.8)`}><path d={WORDMARK_2.d} fill="url(#hero-silver)" /></g></>)
    : <g transform={`translate(${800 - (WORDMARK.width * sWord) / 2} 858) scale(${sWord})`}><path d={WORDMARK.d} fill="url(#hero-silver)" /></g>;
  const ruleY = portrait ? 1110 : 884, rx = portrait ? [80, 820] : [350, 1250];

  return (
    <div ref={wrap} className={`brand-hero ${freeze ? 'frozen' : 'playing'} ${portrait ? 'portrait' : 'landscape'}`} aria-hidden="true" style={{ aspectRatio: `${L.w} / ${L.h}` }}>
      <svg className="bh-layer" viewBox={`0 0 ${L.w} ${L.h}`}>
        <g className="bh-hud" fill="none" stroke="#cdd5dd" strokeOpacity=".28" strokeWidth="1.5">
          <path d={`M30 30v50M30 30h50M${L.w - 30} 30v50M${L.w - 30} 30h-50M30 ${L.h - 30}v-50M30 ${L.h - 30}h50M${L.w - 30} ${L.h - 30}v-50M${L.w - 30} ${L.h - 30}h-50`} />
        </g>
        <g transform={`translate(${L.ox} ${L.oy}) scale(${L.k})`}>
          <g className="bh-shield" dangerouslySetInnerHTML={{ __html: parts.shield }} />
        </g>
      </svg>
      <canvas ref={cv} className="bh-layer bh-canvas" />
      <svg className="bh-layer" viewBox={`0 0 ${L.w} ${L.h}`}>
        <g transform={`translate(${L.ox} ${L.oy}) scale(${L.k})`}><g className="bh-lower" dangerouslySetInnerHTML={{ __html: parts.lower }} /></g>
        <g className="bh-word">{word}</g>
        <g className="bh-rule"><path d={`M${rx[0]} ${ruleY}H${rx[1]}`} stroke="#6f7f47" strokeWidth="2.5" /><path d={`M${L.w / 2 - 9} ${ruleY}l9 -9l9 9l-9 9z`} fill="#e5322d" /></g>
      </svg>
    </div>
  );
}
