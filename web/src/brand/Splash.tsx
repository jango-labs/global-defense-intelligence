import { lazy, Suspense, useCallback, useEffect, useState } from 'react';

// The hero (canvas + land dataset) is a separate chunk, fetched only when the intro is actually shown.
const BrandHero = lazy(() => import('./BrandHero').then((m) => ({ default: m.BrandHero })));

const KEY = 'gdi.intro.seen';
/** Shows the cinematic reveal once per browser session. Never blocks the app (it loads underneath); Skip / Esc / click dismisses; reduced motion gets a brief static frame. */
export function Splash({ reducedMotion, force = false }: { reducedMotion: boolean; force?: boolean }) {
  const [show, setShow] = useState(() => { try { return force || /[?&]intro/.test(location.search) || (!sessionStorage.getItem(KEY) && !/[?&]nosplash/.test(location.search) && !navigator.webdriver); } catch { return true; } });
  const [leaving, setLeaving] = useState(false);
  const [canvasOk] = useState(() => { try { return !!document.createElement('canvas').getContext('2d'); } catch { return false; } });
  const close = useCallback(() => {
    setLeaving(true); try { sessionStorage.setItem(KEY, '1'); } catch { /* storage unavailable: just don't remember */ }
    window.setTimeout(() => setShow(false), 650);
  }, []);
  useEffect(() => {
    if (!show) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' || e.key === 'Enter' || e.key === ' ') close(); };
    window.addEventListener('keydown', onKey);
    const fallback = (reducedMotion || !canvasOk) ? window.setTimeout(close, 1800) : 0;
    return () => { window.removeEventListener('keydown', onKey); window.clearTimeout(fallback); };
  }, [show, close, reducedMotion, canvasOk]);
  if (!show) return null;
  return (
    <div className={`splash ${leaving ? 'leaving' : ''}`} role="dialog" aria-label="Global Defense Intelligence" onClick={close}>
      {reducedMotion || !canvasOk
        ? <img className="splash-static" src="/brand/gdi-emblem.svg" alt="" />
        : <Suspense fallback={null}><BrandHero onDone={() => window.setTimeout(close, 700)} /></Suspense>}
      <span className="sr-only">Global Defense Intelligence</span>
      <button className="splash-skip" onClick={(e) => { e.stopPropagation(); close(); }}>Skip intro</button>
    </div>
  );
}

/** Stand-alone stage used for design review and poster capture: /?brand=hero (live) or /?brand=hero&freeze=1 (final frame). */
export function BrandStage({ freeze }: { freeze: boolean }) {
  return <div className="splash" style={{ cursor: 'default' }}><Suspense fallback={null}><BrandHero freeze={freeze} /></Suspense></div>;
}
