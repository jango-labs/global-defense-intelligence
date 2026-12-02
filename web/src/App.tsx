import { useCallback, useEffect, useMemo, useState } from 'react';
import { AnimatePresence } from 'framer-motion';
import { Globe2, History, Sparkles, X } from 'lucide-react';
import { Globe, type FocusRequest } from './globe/Globe';
import { FlatMap, webglAvailable } from './globe/FlatMap';
import { loadGeo, type GeoBundle } from './globe/geo';
import { Backdrop } from './components/Backdrop';
import { TopNav, LiveFeed, Legend, StatsBar, Overlay } from './components/Panels';
import { CountryPanel } from './components/CountryPanel';
import { BriefingView } from './components/Briefing';
import { SearchView } from './components/SearchView';
import { SourcesView } from './components/SourcesView';
import { Timeline, periodFor, WINDOW_DAYS, type TimelineMode } from './components/Timeline';
import { EntityProfileView, type NavHandlers } from './components/EntityProfile';
import { GraphExplorer } from './components/GraphExplorer';
import { AskPanel } from './components/AskPanel';
import { WatchPanel } from './components/WatchPanel';
import { Splash } from './brand/Splash';
import { api, intel, marketApi, watchApi, type MarketOverview, type WatchItem, type Article, type EntityGeo, type GlobeStatus, type Stats, type TimelineData } from './lib/api';

const FEED_REFRESH_MS = 5 * 60 * 1000;
const STATUS_REFRESH_MS = 10 * 60 * 1000;
type KView = { type: 'entity'; id: number } | { type: 'graph'; start: { entity?: number; country?: string }; nonce: number };

function useMedia(q: string) {
  const [m, setM] = useState(() => matchMedia(q).matches);
  useEffect(() => { const mq = matchMedia(q); const on = () => setM(mq.matches); mq.addEventListener('change', on); return () => mq.removeEventListener('change', on); }, [q]);
  return m;
}
function useWindowSize() {
  const [s, setS] = useState({ w: innerWidth, h: innerHeight });
  useEffect(() => { const on = () => setS({ w: innerWidth, h: innerHeight }); addEventListener('resize', on); return () => removeEventListener('resize', on); }, []);
  return s;
}
const isoDay = (d: Date) => d.toISOString().slice(0, 10);

export default function App() {
  const reducedMotion = useMedia('(prefers-reduced-motion: reduce)');
  const compact = useMedia('(max-width: 760px)');
  const tablet = useMedia('(max-width: 1180px)');
  const { w, h } = useWindowSize();
  const [intro, setIntro] = useState(0);
  useEffect(() => {   // pause the header mark's idle animation while the tab is hidden
    const f = () => document.documentElement.setAttribute('data-idle-paused', String(document.hidden));
    document.addEventListener('visibilitychange', f); return () => document.removeEventListener('visibilitychange', f);
  }, []);
  const hiQuality = useMemo(() => !matchMedia('(pointer: coarse)').matches && (navigator.hardwareConcurrency ?? 4) >= 6 && Math.min(screen.width, screen.height) >= 700, []);
  const gl = useMemo(webglAvailable, []);

  const [geo, setGeo] = useState<GeoBundle | null>(null);
  const [geoErr, setGeoErr] = useState<string | null>(null);
  const [globe, setGlobe] = useState<GlobeStatus | null>(null);
  const [globeState, setGlobeState] = useState<'loading' | 'ok' | 'offline'>('loading');
  const [stats, setStats] = useState<Stats | null>(null);
  const [volumeMode, setVolumeMode] = useState(false);
  const [hover, setHover] = useState<{ idx: number; x: number; y: number }>({ idx: -1, x: 0, y: 0 });
  const [sel, setSel] = useState(-1);
  const [focus, setFocus] = useState<FocusRequest | null>(null);
  const [pinnedArticle, setPinnedArticle] = useState<number | null>(null);
  const [feedOpen, setFeedOpen] = useState(false);
  const [overlay, setOverlay] = useState<null | 'briefing' | 'search' | 'sources' | 'menu'>(null);
  const [searchSeed, setSearchSeed] = useState<string>('');
  const [homeNonce, setHomeNonce] = useState(0);
  // historical timeline
  const [tlMode, setTlMode] = useState<TimelineMode>('live');
  const [tlRange, setTlRange] = useState<{ from: string; to: string } | null>(null);
  const [tlData, setTlData] = useState<TimelineData | null>(null);
  const [tlLoading, setTlLoading] = useState(false);
  const [tlErr, setTlErr] = useState<string | null>(null);
  const [tlIndex, setTlIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  // connected intelligence: profile / graph stack, entity geographic overlay
  const [kstack, setKstack] = useState<KView[]>([]);
  const [entityGeo, setEntityGeo] = useState<EntityGeo | null>(null);
  // Ask GDI analyst panel and its "show on globe" overlay (countries named by the answer's cited sources)
  const [askOpen, setAskOpen] = useState(false);
  const [askGeo, setAskGeo] = useState<{ label: string; countries: { iso2: string; n: number }[] } | null>(null);
  // Watch panel (watchlists + alert inbox) shares the left side with Ask GDI; only one is open at a time
  const [watchOpen, setWatchOpen] = useState(false);
  const [watchCount, setWatchCount] = useState(0);
  // globe layer: news (default) | official procurement records by buyer country | latest published military expenditure
  const [layer, setLayer] = useState<'news' | 'procurement' | 'budget'>('news');
  const [market, setMarket] = useState<MarketOverview | null>(null);
  const [watchSeed, setWatchSeed] = useState<WatchItem | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => watchApi.alerts('new').then((r) => alive && setWatchCount(r.new)).catch(() => undefined);
    load();
    const id = setInterval(() => { if (!document.hidden) load(); }, STATUS_REFRESH_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  useEffect(() => { loadGeo(hiQuality).then(setGeo).catch((e) => setGeoErr(String(e))); }, [hiQuality]);

  // live news-driven colouring, refreshed slowly (the server caches it)
  useEffect(() => {
    let alive = true;
    const load = () => {
      api.globe(volumeMode ? 'volume' : 'recency').then((g) => { if (alive) { setGlobe(g); setGlobeState('ok'); } }).catch(() => alive && setGlobeState('offline'));
      api.stats().then((s) => alive && setStats(s)).catch(() => alive && setStats(null));
    };
    load();
    const id = setInterval(() => { if (!document.hidden) load(); }, STATUS_REFRESH_MS);
    return () => { alive = false; clearInterval(id); };
  }, [volumeMode]);

  // timeline data for the chosen range (actual stored publication dates, cached per-day aggregate)
  useEffect(() => {
    setPlaying(false);
    if (tlMode === 'live') { setTlData(null); setTlErr(null); return; }
    const today = new Date();
    const since = tlMode === 'custom' && tlRange ? tlRange.from : isoDay(new Date(today.getTime() - (Number(tlMode) - 1) * 86400e3));
    const until = tlMode === 'custom' && tlRange ? tlRange.to : isoDay(today);
    const ac = new AbortController();
    setTlLoading(true); setTlErr(null);
    intel.timeline(since, until, ac.signal).then((d) => { setTlData(d); setTlIndex(d.days.length - 1); setTlLoading(false); })
      .catch((e) => { if (e.name !== 'AbortError') { setTlErr(e.message); setTlLoading(false); } });
    return () => ac.abort();
  }, [tlMode, tlRange]);

  const historical = tlMode !== 'live' && !!tlData && tlData.days.length > 0;
  const period = historical ? periodFor(tlData!.days, Math.min(tlIndex, tlData!.days.length - 1)) : null;
  // historical frame: "new" = articles on the playhead day; "recent" = the 7 days ending at the playhead
  const histGlobe = useMemo<GlobeStatus | null>(() => {
    if (!historical) return null;
    const i = Math.min(tlIndex, tlData!.days.length - 1);
    const countries = Object.entries(tlData!.countries).map(([iso2, s]) => {
      const day = s[i], win = s.slice(Math.max(0, i - WINDOW_DAYS + 1), i + 1).reduce((a, b) => a + b, 0);
      return { iso2, status: (day ? 'day' : win ? 'week' : 'none') as 'day' | 'week' | 'none', count_24h: day, count_7d: win, count_window: win, last_published_at: null };
    }).filter((c) => c.count_window > 0);
    return { generated_at: '', last_ingest_at: globe?.last_ingest_at ?? null, fresh_hours: 24, recent_days: WINDOW_DAYS,
      max_count: Math.max(0, ...countries.map((c) => c.count_window)), countries };
  }, [historical, tlData, tlIndex, globe?.last_ingest_at]);
  const windowCount = useMemo(() => {
    if (!historical) return 0;
    const i = Math.min(tlIndex, tlData!.days.length - 1);
    return tlData!.totals.slice(Math.max(0, i - WINDOW_DAYS + 1), i + 1).reduce((a, b) => a + b, 0);
  }, [historical, tlData, tlIndex]);
  // entity geographic activity overlay: countries coloured by articles naming the entity
  const geoGlobe = useMemo<GlobeStatus | null>(() => askGeo ? {
    generated_at: '', last_ingest_at: globe?.last_ingest_at ?? null, fresh_hours: 24, recent_days: 7, max_count: Math.max(0, ...askGeo.countries.map((c) => c.n)),
    countries: askGeo.countries.map((c) => ({ iso2: c.iso2, status: 'week' as const, count_24h: 0, count_7d: c.n, count_window: c.n, last_published_at: null })),
  } : entityGeo ? {
    generated_at: '', last_ingest_at: globe?.last_ingest_at ?? null, fresh_hours: 24, recent_days: 7, max_count: Math.max(0, ...entityGeo.countries.map((c) => c.articles)),
    countries: entityGeo.countries.map((c) => ({ iso2: c.iso2, status: 'week' as const, count_24h: 0, count_7d: c.articles, count_window: c.articles, last_published_at: c.last_published_at })),
  } : null, [askGeo, entityGeo, globe?.last_ingest_at]);
  useEffect(() => {
    if (layer === 'news' || market) return;
    const ac = new AbortController();
    marketApi.overview(ac.signal).then(setMarket).catch(() => setLayer('news'));
    return () => ac.abort();
  }, [layer, market]);
  const layerGlobe = useMemo<GlobeStatus | null>(() => {
    if (layer === 'news' || !market || geoGlobe || historical) return null;
    const rows = layer === 'procurement' ? market.countries.map((c) => ({ iso2: c.iso2, v: c.n })) : market.budget.filter((b) => b.usd_m).map((b) => ({ iso2: b.iso2, v: Math.round(b.usd_m!) }));
    return { generated_at: '', last_ingest_at: globe?.last_ingest_at ?? null, fresh_hours: 24, recent_days: 365, max_count: Math.max(0, ...rows.map((r) => r.v)),
      countries: rows.map((r) => ({ iso2: r.iso2, status: 'week' as const, count_24h: 0, count_7d: r.v, count_window: r.v, last_published_at: null })) };
  }, [layer, market, geoGlobe, historical, globe?.last_ingest_at]);
  const layerNote = layer === 'procurement' && market
    ? `Official procurement records by buyer country, last 12 months (${market.countries.length} countries; ${market.countries_with_official_records} with official records). Uncoloured countries have no adopted feed: a coverage gap, not absence of procurement. ${Math.round((market.non_us_events / Math.max(1, market.total_events)) * 100)}% of stored records are non-US.`
    : layer === 'budget' && market ? `Latest military expenditure in constant US$ (SIPRI, ${market.budget_countries} countries). Annual statistics, not procurement.` : null;
  const shown = geoGlobe ?? layerGlobe ?? histGlobe ?? globe;
  const effVolume = geoGlobe || layerGlobe ? true : volumeMode;

  const [stateArr, stateVersion] = useMemo(() => {
    const a = new Uint8Array(256 * 4);
    if (geo && shown) {
      const max = Math.max(1, shown.max_count);
      for (const c of shown.countries) for (const idx of geo.byIso2.get(c.iso2) ?? []) {
        a[idx * 4] = c.status === 'day' ? 2 : c.status === 'week' ? 1 : 0;
        a[idx * 4 + 1] = c.count_window > 0 ? Math.max(18, Math.round((Math.log1p(c.count_window) / Math.log1p(max)) * 255)) : 0;
      }
    }
    return [a, Date.now()] as const;
  }, [geo, shown]);

  const select = useCallback((idx: number | null, opts?: { pin?: number | null }) => {
    if (!geo || idx === null || idx < 0) { setSel(-1); setPinnedArticle(null); return; }
    setSel(idx);
    setPinnedArticle(opts?.pin ?? null);
    const [lon, lat] = geo.countries[idx].centroid;
    setFocus({ lon, lat, nonce: Date.now() });
    if (tablet) setFeedOpen(false);
  }, [geo, tablet]);

  const selectIso = useCallback((iso2: string, pin?: number | null) => {
    const idxs = geo?.byIso2.get(iso2);
    if (idxs?.length) select(idxs[0], { pin: pin ?? null });
  }, [geo, select]);

  // test hooks for the browser suite (no data beyond what the page already shows)
  useEffect(() => { (window as unknown as Record<string, unknown>).__gdiSelect = (idx: number | null) => select(idx); }, [select]);
  useEffect(() => { (window as unknown as Record<string, unknown>).__gdiState = { state: stateArr, globe: shown, live: globe, countries: geo?.countries, period, tlIndex }; }, [stateArr, shown, globe, geo, period, tlIndex]);

  const goHome = useCallback(() => {
    select(null); setOverlay(null); setKstack([]); setFeedOpen(false); setEntityGeo(null); setAskOpen(false); setWatchOpen(false); setAskGeo(null); setTlMode('live'); setHover({ idx: -1, x: 0, y: 0 }); setHomeNonce((n) => n + 1);
  }, [select]);

  const nav: NavHandlers = useMemo(() => ({
    openEntity: (id) => { setOverlay(null); setKstack((s) => [...s, { type: 'entity', id }]); },
    openCountry: (iso) => { setKstack([]); setOverlay(null); selectIso(iso); },
    openGraph: (start) => { setOverlay(null); setKstack((s) => [...s, { type: 'graph', start, nonce: Date.now() }]); },
    watchItem: (it) => { setOverlay(null); setKstack([]); setAskOpen(false); setWatchSeed({ ...it }); setWatchOpen(true); },
    showOnGlobe: (id) => { setKstack([]); setOverlay(null); select(null); setAskGeo(null); intel.entityGeo(id).then(setEntityGeo).catch(() => setEntityGeo(null)); },
  }), [select, selectIso]);

  const askNav: NavHandlers = useMemo(() => compact ? { ...nav, openCountry: (iso) => { setAskOpen(false); nav.openCountry(iso); } } : nav, [nav, compact]);
  const showAskOnGlobe = useCallback((label: string, countries: { iso2: string; n: number }[]) => {
    setEntityGeo(null); setTlMode('live'); select(null); setAskGeo({ label, countries }); if (compact) setAskOpen(false);
    const top = [...countries].sort((x, y) => y.n - x.n)[0];
    const idx = top && geo?.byIso2.get(top.iso2)?.[0];
    if (geo && idx !== undefined && idx !== null) { const [lon, lat] = geo.countries[idx].centroid; setFocus({ lon, lat, nonce: Date.now() }); }
  }, [compact, select, geo]);
  const toggleAsk = useCallback(() => { setAskOpen((v) => { if (!v && compact) select(null); return !v; }); setWatchOpen(false); setOverlay(null); setFeedOpen(false); }, [compact, select]);
  const toggleWatch = useCallback(() => { setWatchOpen((v) => { if (!v && compact) select(null); return !v; }); setWatchSeed(null); setAskOpen(false); setOverlay(null); setFeedOpen(false); }, [compact, select]);
  const leftOpen = askOpen || watchOpen;

  const pickArticle = (a: Article) => {
    const prim = a.countries.find((c) => c.role === 'primary') ?? a.countries[0];
    if (prim) selectIso(prim.iso2, a.id);
    else window.open(a.url, '_blank', 'noopener,noreferrer');
    setOverlay(null);
  };

  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape' && !overlay && !kstack.length) select(null); };
    addEventListener('keydown', k); return () => removeEventListener('keydown', k);
  }, [overlay, kstack.length, select]);

  const selMeta = geo && sel >= 0 ? geo.countries[sel] : null;
  // Free layout area for the globe (insets in px): between feed / panel / header and the timeline + metrics at the bottom.
  const sheetH = Math.round(h * 0.58);
  const askW = w > 1420 ? 520 : w > 1180 ? 470 : Math.min(500, w - 32);
  const askLeft = (askOpen || watchOpen) && !compact && (tablet ? (w - askW - 32 - (selMeta ? Math.min(440, w - 32) + 32 : 16) > 360 ? askW + 32 : 16) : askW + 44);
  const insets = compact
    ? { left: 8, right: 8, top: 66, bottom: selMeta ? sheetH + 8 : 150 }
    : tablet
      ? { left: askLeft || 16, right: selMeta ? Math.min(440, w - 32) + 32 : 16, top: 80, bottom: 150 }
      : { left: askLeft || (w > 1420 ? 330 : 300) + 44, right: selMeta ? (w > 1420 ? 470 : 420) + 44 : 44, top: 80, bottom: 176 };
  const freeW = Math.max(120, w - insets.left - insets.right), freeH = Math.max(120, h - insets.top - insets.bottom);
  const centerOffset = insets.left + freeW / 2 - w / 2;
  const centerOffsetY = h / 2 - (insets.top + freeH / 2);
  const fitRadiusPx = compact && selMeta ? freeW * 0.5 : (Math.min(freeW, freeH) / 2) * (compact ? 0.92 : 0.94);
  const top = kstack[kstack.length - 1];
  const hoverCount = (iso: string) => shown?.countries.find((x) => x.iso2 === iso);

  return (
    <div className="gdi-root">
      <Backdrop />
      {geo && gl && (
        <div className={hover.idx >= 0 ? 'contents over-country' : 'contents'}>
          <Globe geo={geo} state={stateArr} stateVersion={stateVersion} hoverIdx={hover.idx} selIdx={sel} volumeMode={effVolume} reducedMotion={reducedMotion}
            hiQuality={hiQuality} focus={focus} resetNonce={homeNonce} centerOffsetPx={centerOffset} centerOffsetYPx={centerOffsetY} fitRadiusPx={fitRadiusPx}
            onHover={(idx, x, y) => setHover((h0) => (h0.idx === idx && idx < 0 ? h0 : { idx, x, y }))} onSelect={(i) => select(i)} labelFor={(i) => geo.countries[i].name} />
        </div>
      )}
      {geo && !gl && <FlatMap geo={geo} state={stateArr} selIdx={sel} hoverIdx={hover.idx} volumeMode={effVolume} onHover={(idx, x, y) => setHover({ idx, x, y })} onSelect={(i) => select(i)} />}
      {!geo && !geoErr && <div className="absolute inset-0 grid place-items-center text-[color:var(--muted)] z-10">Loading geography…</div>}
      {geoErr && <div className="absolute inset-0 grid place-items-center text-red-300 z-10">Could not load country geometry: {geoErr}</div>}

      {hover.idx >= 0 && geo && hover.idx !== sel && (
        <div className="tooltip" style={{ left: hover.x, top: hover.y }} role="tooltip">
          {geo.countries[hover.idx].name}
          {(() => { const c = hoverCount(geo.countries[hover.idx].iso2); if (!c || !c.count_window) return null;
            return <span className="ml-2 font-normal text-[color:var(--muted)]">{geoGlobe ? (entityGeo ? `${c.count_window} article(s) naming ${entityGeo.entity.name}` : `${c.count_window} cited source(s) in the answer`) : layerGlobe ? (layer === 'budget' ? `${c.count_window.toLocaleString()} US$ million (${market?.budget.find((b) => b.iso2 === geo.countries[hover.idx].iso2)?.year ?? ''})` : `${c.count_window} official record(s)`) : historical ? `${c.count_24h} on ${period!.label.split(' – ').pop()} · ${c.count_7d} in window` : `${c.count_24h} today · ${c.count_7d} this week`}</span>; })()}
        </div>
      )}

      <TopNav onHome={goHome} onBriefing={() => setOverlay('briefing')} onSources={() => setOverlay('sources')} onSearch={() => { setSearchSeed(''); setOverlay('search'); }}
        onMenu={() => setOverlay('menu')} onFeed={() => setFeedOpen((v) => !v)} onAsk={toggleAsk} askOpen={askOpen} onWatch={toggleWatch} watchOpen={watchOpen} watchCount={watchCount} onGraph={() => nav.openGraph(selMeta ? { country: selMeta.iso2 } : {})} />
      {!(compact && selMeta) && !leftOpen && <LiveFeed open={feedOpen} refreshMs={FEED_REFRESH_MS} onPick={pickArticle} onViewAll={() => { setSearchSeed(''); setOverlay('search'); }} onClose={() => setFeedOpen(false)} />}
      {!(compact && selMeta) && !leftOpen && geo && (
        <Legend volumeMode={effVolume} setVolumeMode={setVolumeMode} lastIngest={globe?.last_ingest_at ?? null} freshHours={historical ? 24 : globe?.fresh_hours ?? 24} recentDays={historical ? WINDOW_DAYS : globe?.recent_days ?? 7}
          countries={geo.countries} onJump={(i) => select(i)} status={globeState} collapsible={tablet} layer={layer} setLayer={setLayer} layerNote={layerNote} />
      )}
      {(historical || entityGeo || askGeo) && !(compact && selMeta) && !(compact && leftOpen) && (
        <div className="viewing glass" style={compact ? undefined : { left: w / 2 + centerOffset }} role="status">
          {askGeo ? <><Sparkles size={15} /> Countries in Ask GDI answer: <b className="ask-geo-q">{askGeo.label}</b> <span className="kmeta">colour = cited sources per country</span>
            {!askOpen && <button className="nav-btn" style={{ height: 28 }} onClick={() => setAskOpen(true)}>Answer</button>}</>
            : entityGeo ? <><Globe2 size={15} /> Geographic activity: <b>{entityGeo.entity.name}</b> <span className="kmeta">colour = articles naming it per country</span>
            <button className="nav-btn" style={{ height: 28 }} onClick={() => nav.openEntity(entityGeo.entity.id)}>Profile</button></>
            : <><History size={15} /> Historical view: <b>{period?.label}</b> <span className="kmeta">“new” = that day</span></>}
          <button className="nav-btn" style={{ height: 28 }} onClick={() => { setAskGeo(null); setEntityGeo(null); if (!entityGeo && !askGeo) setTlMode('live'); }} aria-label="Back to live view"><X size={15} /> Live</button>
        </div>
      )}
      {!tablet && <StatsBar stats={stats} centerX={w / 2 + centerOffset} compact={!!selMeta} />}
      {!(compact && selMeta) && (
        <Timeline mode={tlMode} setMode={(m, r) => { setEntityGeo(null); setAskGeo(null); if (r) setTlRange(r); setTlMode(m); }} data={tlData} loading={tlLoading} error={tlErr}
          index={tlIndex} setIndex={setTlIndex} playing={playing} setPlaying={setPlaying} speed={speed} setSpeed={setSpeed} windowCount={windowCount}
          centerX={w / 2 + centerOffset} compact={tablet} />
      )}

      <AnimatePresence>
        {askOpen && <AskPanel key="ask" onClose={() => setAskOpen(false)} nav={askNav} onShowGlobe={showAskOnGlobe} compact={compact} reducedMotion={reducedMotion} />}
      </AnimatePresence>
      <AnimatePresence>
        {watchOpen && <WatchPanel key="watch" onClose={() => setWatchOpen(false)} nav={askNav} countries={geo?.countries.map((c) => ({ iso2: c.iso2, name: c.name })) ?? []} compact={compact}
          reducedMotion={reducedMotion} onCount={setWatchCount} seed={watchSeed} />}
      </AnimatePresence>
      <AnimatePresence mode="wait">
        {selMeta && <CountryPanel key={selMeta.iso2 + (period?.until ?? '')} iso2={selMeta.iso2} name={selMeta.name} pinnedArticleId={pinnedArticle} onClose={() => select(null)}
          onSwitchCountry={(iso) => selectIso(iso)} reducedMotion={reducedMotion} compact={compact} period={period} onOpenEntity={nav.openEntity}
          onOpenGraph={(iso) => nav.openGraph({ country: iso })} onWatch={(iso, name) => nav.watchItem?.({ target_type: 'country', target_ref: iso, label: name })} />}
      </AnimatePresence>

      <Splash key={intro} reducedMotion={reducedMotion} force={intro > 0} />
      <Overlay open={overlay === 'briefing'} onClose={() => setOverlay(null)} title="Today's Global Defense Briefing" wide><BriefingView onPickArticle={pickArticle} /></Overlay>
      <Overlay open={overlay === 'search'} onClose={() => setOverlay(null)} title="Intelligence Search" wide><SearchView seed={searchSeed} onPickArticle={pickArticle} onOpenEntity={nav.openEntity} /></Overlay>
      <Overlay open={overlay === 'sources'} onClose={() => setOverlay(null)} title="Sources & Ingestion Health"><SourcesView /></Overlay>
      <Overlay open={overlay === 'menu'} onClose={() => setOverlay(null)} title="Menu">
        <div className="p-5 flex flex-col gap-2">
          <button className="nav-btn justify-start" onClick={() => { setOverlay(null); setWatchOpen(false); setAskOpen(true); }}>Ask GDI: evidence-grounded analyst</button>
          <button className="nav-btn justify-start" onClick={() => { setOverlay(null); setAskOpen(false); setWatchSeed(null); setWatchOpen(true); }}>Watchlists &amp; alerts</button>
          <button className="nav-btn justify-start" onClick={() => setOverlay('briefing')}>Today's briefing &amp; briefing history</button>
          <button className="nav-btn justify-start" onClick={() => setOverlay('search')}>Search, contractors &amp; archive</button>
          <button className="nav-btn justify-start" onClick={() => nav.openGraph({})}>Knowledge graph explorer</button>
          <button className="nav-btn justify-start" onClick={() => { setOverlay(null); setTlMode('30'); }}>Historical timeline (last 30 days)</button>
          <button className="nav-btn justify-start" onClick={() => setOverlay('sources')}>Sources &amp; ingestion health</button>
          <button className="nav-btn justify-start" onClick={() => { setOverlay(null); setIntro((n) => n + 1); }}>Replay the opening sequence</button>
          <a className="nav-btn justify-start no-underline" href="/api/docs" target="_blank" rel="noopener noreferrer">API documentation</a>
          <p className="text-[12.5px] text-[color:var(--muted)] mt-3 leading-relaxed">Global Defense Intelligence aggregates publicly available defense news. Headlines link to the original publishers; summaries are generated from publisher feed text and are labelled. Country colours, timelines and relationships are computed from stored articles only.</p>
        </div>
      </Overlay>
      <Overlay open={!!top} onClose={() => setKstack([])} onBack={kstack.length > 1 ? () => setKstack((s) => s.slice(0, -1)) : undefined}
        title={top?.type === 'graph' ? 'Knowledge Graph Explorer' : 'Intelligence Profile'} wide>
        {top?.type === 'entity' && <EntityProfileView key={top.id} id={top.id} nav={nav} />}
        {top?.type === 'graph' && <GraphExplorer key={top.nonce} start={top.start} nav={nav} />}
      </Overlay>
    </div>
  );
}
