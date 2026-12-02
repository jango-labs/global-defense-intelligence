// Historical timeline under the globe. Data comes from /api/timeline (cached per-country per-day counts built from stored
// publication dates); playback only moves a playhead over that data, so frames need no extra requests.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Play, Pause, Radio, CalendarRange, X } from 'lucide-react';
import type { TimelineData } from '../lib/api';

export type TimelineMode = 'live' | '7' | '30' | '90' | 'custom';
export interface Period { since: string; until: string; label: string } // ISO datetimes (UTC) for API queries
export const WINDOW_DAYS = 7; // a frame shows the 7 days ending at the playhead ("new" = the playhead day itself)

const fmt = (d: string, opts: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric' }) => new Date(d + 'T12:00:00Z').toLocaleDateString(undefined, opts);
export function periodFor(days: string[], i: number): Period {
  const end = days[i], start = days[Math.max(0, i - (WINDOW_DAYS - 1))];
  return { since: `${start}T00:00:00Z`, until: `${end}T23:59:59Z`, label: start === end ? fmt(end) : `${fmt(start)} – ${fmt(end, { month: 'short', day: 'numeric', year: 'numeric' })}` };
}

export function Timeline(p: {
  mode: TimelineMode; setMode: (m: TimelineMode, custom?: { from: string; to: string }) => void;
  data: TimelineData | null; loading: boolean; error: string | null;
  index: number; setIndex: (i: number) => void; playing: boolean; setPlaying: (v: boolean) => void; speed: number; setSpeed: (v: number) => void;
  windowCount: number; centerX: number; compact: boolean;
}) {
  const [showCustom, setShowCustom] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const [from, setFrom] = useState(new Date(Date.now() - 30 * 86400e3).toISOString().slice(0, 10));
  const [to, setTo] = useState(today);
  const live = p.mode === 'live';
  const n = p.data?.days.length ?? 0;
  const spark = useMemo(() => {
    if (!p.data || !n) return '';
    const max = Math.max(1, ...p.data.totals);
    return p.data.totals.map((v, i) => `${(i / Math.max(1, n - 1)) * 100},${30 - (v / max) * 26}`).join(' ');
  }, [p.data, n]);
  const raf = useRef<number | null>(null);
  useEffect(() => {
    if (!p.playing || !n) return;
    const step = 900 / p.speed;
    let last = performance.now();
    const tick = (t: number) => {
      if (t - last >= step) {
        last = t;
        if (p.index >= n - 1) { p.setPlaying(false); return; }
        p.setIndex(p.index + 1);
        return;
      }
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => { if (raf.current) cancelAnimationFrame(raf.current); };
  }, [p.playing, p.index, n, p.speed]); // eslint-disable-line react-hooks/exhaustive-deps

  const cur = p.data && n ? periodFor(p.data.days, p.index) : null;
  const MODES: [TimelineMode, string][] = [['live', 'Live'], ['7', '7D'], ['30', '30D'], ['90', '90D']];
  return (
    <div className={`timeline glass${live ? ' is-live' : ''}${p.compact ? ' compact' : ''}`} style={p.compact ? undefined : { left: p.centerX }} role="group" aria-label="Historical timeline">
      <div className="tl-modes" role="radiogroup" aria-label="Time range">
        {MODES.map(([m, l]) => (
          <button key={m} role="radio" aria-checked={p.mode === m} className={p.mode === m ? 'on' : ''} onClick={() => { setShowCustom(false); p.setMode(m); }}>
            {m === 'live' && <Radio size={12} />}{l}
          </button>
        ))}
        <button role="radio" aria-checked={p.mode === 'custom'} className={p.mode === 'custom' ? 'on' : ''} onClick={() => setShowCustom((v) => !v)} aria-label="Custom range"><CalendarRange size={13} /></button>
      </div>
      {!live && (
        <>
          <button className="tl-play" onClick={() => { if (p.index >= n - 1) p.setIndex(0); p.setPlaying(!p.playing); }} disabled={!n} aria-label={p.playing ? 'Pause' : 'Play'}>
            {p.playing ? <Pause size={15} /> : <Play size={15} />}
          </button>
          <div className="tl-track">
            <svg viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden><polyline points={spark} /></svg>
            <input type="range" min={0} max={Math.max(0, n - 1)} value={p.index} onChange={(e) => { p.setPlaying(false); p.setIndex(Number(e.target.value)); }}
              aria-label="Timeline position" aria-valuetext={cur?.label} disabled={!n} />
          </div>
          <select className="tl-speed" value={p.speed} onChange={(e) => p.setSpeed(Number(e.target.value))} aria-label="Playback speed">
            {[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v}×</option>)}
          </select>
          <div className="tl-label" aria-live="polite">
            {p.loading ? 'Loading…' : p.error ? p.error : cur ? <><b>{cur.label}</b><span>{p.windowCount} articles in window</span></> : '—'}
          </div>
        </>
      )}
      {live && <div className="tl-label live">Showing the latest reporting · choose a range to replay stored history</div>}
      {showCustom && (
        <div className="tl-custom glass">
          <label>From<input type="date" className="ctl" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>To<input type="date" className="ctl" value={to} min={from} max={today} onChange={(e) => setTo(e.target.value)} /></label>
          <button className="briefing-btn" style={{ height: 34, fontSize: 13 }} onClick={() => { setShowCustom(false); p.setMode('custom', { from, to }); }}>Apply</button>
          <button className="nav-btn" style={{ height: 34 }} onClick={() => setShowCustom(false)} aria-label="Close custom range"><X size={16} /></button>
        </div>
      )}
    </div>
  );
}
