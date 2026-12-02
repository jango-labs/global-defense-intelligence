import { useEffect, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { FileText, Home, Layers, Network, ArrowLeft, Search, Menu, ArrowRight, Info, Globe2, Newspaper, Radio, Rss, X, Crosshair, ChevronUp, Sparkles, Eye } from 'lucide-react';
import { api, flagEmoji, timeAgo, DOMAINS, type Article, type Stats, ApiError } from '../lib/api';
import { DOMAIN_ICON } from './icons';
import { BrandMark } from '../brand/BrandMark';
import type { CountryMeta } from '../globe/geo';

export function TopNav(p: { onHome: () => void; onGraph: () => void; onBriefing: () => void; onSources: () => void; onSearch: () => void; onMenu: () => void; onFeed: () => void; onAsk: () => void; askOpen: boolean; onWatch: () => void; watchOpen: boolean; watchCount: number }) {
  return (
    <header className="gdi-header">
      <button className="brand-home flex items-center gap-3 min-w-0" onClick={p.onHome} title="Home: back to the rotating globe">
        <span className="logo"><BrandMark size={54} /></span>
        <div className="min-w-0 text-left">
          <div className="brand-title"><span className="brand-long">Global <span className="accent">Defense</span> Intelligence</span><span className="brand-short">G<span className="accent">D</span>I</span></div>
          <div className="brand-sub">Defense &amp; security news, mapped by country and domain</div>
        </div>
      </button>
      <div className="flex-1" />
      <button className="briefing-btn flex-none" onClick={p.onBriefing}><FileText size={20} /><span><span className="long">Today's Global </span>Briefing</span></button>
      <div className="flex-1 only-wide" />
      <nav className="flex items-center gap-1" aria-label="Main">
        <button className="nav-btn hide-phone" onClick={p.onHome} aria-label="Home" title="Back to the rotating globe"><Home size={20} /><span className="only-wide">Home</span></button>
        <button className="nav-btn only-compact" onClick={p.onFeed} aria-label="Global feed"><Newspaper size={20} /></button>
        <button className={`nav-btn ask-nav-btn ${p.askOpen ? 'on' : ''}`} onClick={p.onAsk} aria-label="Ask GDI" aria-pressed={p.askOpen} title="Ask GDI: evidence-grounded analyst"><Sparkles size={19} /><span className="only-wide">Ask GDI</span></button>
        <button className={`nav-btn watch-nav-btn ${p.watchOpen ? 'on' : ''}`} onClick={p.onWatch} aria-label={p.watchCount ? `Watch, ${p.watchCount} new alerts` : 'Watch'} aria-pressed={p.watchOpen} title="Watchlists and alerts"><Eye size={19} /><span className="only-wide">Watch</span>{p.watchCount > 0 && <span className="watch-badge nav">{p.watchCount > 99 ? '99+' : p.watchCount}</span>}</button>
        <button className="nav-btn hide-phone" onClick={p.onGraph} aria-label="Graph" title="Knowledge graph explorer"><Network size={20} /><span className="only-wide">Graph</span></button>
        <button className="nav-btn hide-phone" onClick={p.onSources} aria-label="Sources"><Layers size={20} /><span className="only-wide">Sources</span></button>
        <button className="nav-btn" onClick={p.onSearch} aria-label="Search"><Search size={20} /><span className="only-wide">Search</span></button>
        <button className="nav-btn" onClick={p.onMenu} aria-label="Menu"><Menu size={22} /></button>
      </nav>
    </header>
  );
}

export function LiveFeed(p: { open: boolean; refreshMs: number; onPick: (a: Article) => void; onViewAll: () => void; onClose: () => void }) {
  const [items, setItems] = useState<Article[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const ac = new AbortController();
    api.latest(8, ac.signal).then((r) => { setItems(r); setErr(null); }).catch((e) => { if (e.name !== 'AbortError') setErr((e as ApiError).message); });
    return () => ac.abort();
  }, [tick]);
  useEffect(() => {
    const id = setInterval(() => { if (!document.hidden) setTick((t) => t + 1); }, p.refreshMs);
    return () => clearInterval(id);
  }, [p.refreshMs]);
  return (
    <section className={`feed-panel glass ${p.open ? 'open' : ''}`} aria-label="Global news feed">
      <div className="flex items-center gap-3 px-4 pt-4 pb-2">
        <span className="live-dot" aria-hidden />
        <h2 className="glass-title m-0">Live Global Feed</h2>
        <div className="flex-1" />
        <button className="nav-btn only-compact" style={{ height: 32 }} onClick={p.onClose} aria-label="Close feed"><X size={18} /></button>
      </div>
      <p className="px-4 m-0 text-[11.5px] text-[color:var(--faint)]">Refreshed from the ingestion system every {Math.round(p.refreshMs / 60000)} min</p>
      <div className="px-2 pb-2 pt-1 scroll-y" style={{ maxHeight: 'max(120px, calc(100vh - 640px))' }}>
        {err && <EmptyNote icon={<Radio size={18} />} title="Feed unavailable" body={err} />}
        {!err && items === null && [0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-11 m-2" />)}
        {!err && items?.length === 0 && <EmptyNote icon={<Rss size={18} />} title="No articles ingested yet" body="Stories appear here as soon as the first ingestion run stores verified articles." />}
        {items?.map((a) => {
          const prim = a.countries.find((c) => c.role === 'primary');
          return (
            <button key={a.id} className="feed-item" onClick={() => p.onPick(a)}>
              <span className="flag" aria-hidden>{prim ? flagEmoji(prim.iso2) : '🌐'}</span>
              <span className="min-w-0">
                <span className="clamp2 text-[14px] leading-snug text-[color:var(--text)]">{a.title}</span>
                <span className="block mt-1 text-[11.5px] text-[color:var(--muted)] truncate">{a.source.name}{a.domains.length ? ' · ' + a.domains.map((d) => DOMAINS.find((x) => x.key === d)?.label).join(', ') : ''}</span>
              </span>
              <span className="text-[12px] text-[color:var(--muted)] whitespace-nowrap pt-0.5">{timeAgo(a.published_at)}</span>
            </button>
          );
        })}
      </div>
      <div className="flex justify-end px-4 pb-3">
        <button className="nav-btn text-[14px]" style={{ height: 34, color: '#9fb6ff' }} onClick={p.onViewAll}>View All News <ArrowRight size={16} /></button>
      </div>
    </section>
  );
}

export function EmptyNote(p: { icon: React.ReactNode; title: string; body: string }) {
  return (
    <div className="flex gap-3 items-start m-2 p-3 rounded-lg border border-[rgba(120,150,255,0.15)] bg-[rgba(10,18,40,0.4)]">
      <span className="text-[color:var(--muted)] mt-0.5">{p.icon}</span>
      <div><div className="text-[14px] font-semibold">{p.title}</div><div className="text-[12.5px] text-[color:var(--muted)] mt-0.5 leading-relaxed">{p.body}</div></div>
    </div>
  );
}

export function Legend(p: { volumeMode: boolean; setVolumeMode: (v: boolean) => void; lastIngest: string | null; freshHours: number; recentDays: number; countries: CountryMeta[]; onJump: (idx: number) => void; status: 'ok' | 'offline' | 'loading'; collapsible?: boolean; layer?: 'news' | 'procurement' | 'budget'; setLayer?: (l: 'news' | 'procurement' | 'budget') => void; layerNote?: string | null }) {
  const [open, setOpen] = useState(false);
  const collapsed = !!p.collapsible && !open;
  return (
    <section className={`legend-panel glass ${collapsed ? 'collapsed px-4 py-3' : 'px-5 py-4'}`} aria-label="Country status legend">
      <div className="flex items-center gap-2">
        {p.collapsible ? (
          <button className="glass-title m-0 flex-1 text-left flex items-center gap-2 bg-transparent border-0 p-0 cursor-pointer" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            Country Status <ChevronUp size={16} className={`transition-transform ${open ? '' : 'rotate-180'}`} />
          </button>
        ) : <h2 className="glass-title m-0 flex-1">Country Status</h2>}
        {collapsed && (
          <span className="flex items-center gap-1.5 mr-1" aria-hidden>
            <span className="swatch sm" style={{ background: '#8452ff' }} /><span className="text-[11px] text-[color:var(--muted)]">{p.freshHours}h</span>
            <span className="swatch sm ml-1" style={{ background: '#1f4fd0' }} /><span className="text-[11px] text-[color:var(--muted)]">{p.recentDays}d</span>
          </span>
        )}
        <div className="flex rounded-lg border border-[color:var(--line)] overflow-hidden text-[12px]" role="group" aria-label="Colour by">
          <button className={`px-2.5 py-1 ${!p.volumeMode ? 'bg-[rgba(99,102,241,0.35)] text-white' : 'text-[color:var(--muted)]'}`} aria-pressed={!p.volumeMode} onClick={() => p.setVolumeMode(false)}>Recency</button>
          <button className={`px-2.5 py-1 ${p.volumeMode ? 'bg-[rgba(99,102,241,0.35)] text-white' : 'text-[color:var(--muted)]'}`} aria-pressed={p.volumeMode} onClick={() => p.setVolumeMode(true)}>Volume</button>
        </div>
      </div>
      {!collapsed && <>
      <div className="mt-3 flex flex-col gap-2.5 text-[14px]">
        {p.volumeMode ? (
          <div className="flex items-center gap-3"><span className="swatch" style={{ width: 120, background: 'linear-gradient(90deg,#122a73,#9e66ff)' }} /><span className="text-[13px] text-[color:var(--muted)]">Fewer → more articles ({p.recentDays} days)</span></div>
        ) : (<>
          <div className="flex items-center gap-3"><span className="swatch" style={{ background: '#8452ff' }} />New defense news (last {p.freshHours}h)</div>
          <div className="flex items-center gap-3"><span className="swatch" style={{ background: '#1f4fd0' }} />Recent news (last {p.recentDays} days)</div>
          <div className="flex items-center gap-3"><span className="swatch" style={{ background: '#0b1532' }} />No recent news</div>
        </>)}
        <div className="flex items-center gap-3 text-[13px] text-[color:var(--muted)]"><span className="swatch" style={{ background: 'transparent', borderColor: '#3ee8ff' }} />Hovered<span className="swatch ml-3" style={{ background: 'transparent', borderColor: '#f5c451' }} />Selected</div>
      </div>
      {p.setLayer && (
        <div className="legend-layer">
          <div className="flex rounded-lg border border-[color:var(--line)] overflow-hidden text-[12px]" role="group" aria-label="Globe layer">
            {([['news', 'News'], ['procurement', 'Procurement'], ['budget', 'Budget']] as const).map(([k, lab]) => (
              <button key={k} className={`px-2.5 py-1 flex-1 ${p.layer === k ? 'bg-[rgba(99,102,241,0.35)] text-white' : 'text-[color:var(--muted)]'}`} aria-pressed={p.layer === k} onClick={() => p.setLayer!(k)}>{lab}</button>
            ))}
          </div>
          {p.layerNote && <div className="layer-note">{p.layerNote}</div>}
        </div>
      )}
      <div className="legend-extra">
        <div className="h-px my-3 bg-[rgba(120,150,255,0.15)]" />
        <div className="flex items-start gap-2.5 text-[13px] text-[color:var(--muted)] leading-snug"><Info size={18} className="flex-none mt-0.5" />Click a country to view defense news by domain (Air, Land, Sea, Space, Cyber &amp; AI).</div>
        <label className="flex items-center gap-2 mt-3 text-[12.5px] text-[color:var(--muted)]">
          <Crosshair size={15} />
          <span className="sr-only">Jump to country</span>
          <select className="ctl flex-1" defaultValue="" onChange={(e) => { if (e.target.value !== '') p.onJump(Number(e.target.value)); e.target.value = ''; }}>
            <option value="" disabled>Jump to a country…</option>
            {[...p.countries].filter((c) => c.region !== 'ANTARCTICA').sort((a, b) => a.name.localeCompare(b.name)).map((c) => <option key={c.idx} value={c.idx}>{c.name}</option>)}
          </select>
        </label>
        <div className="mt-2.5 text-[11.5px] text-[color:var(--faint)]">
          {p.status === 'offline' ? 'News data unavailable: intelligence service offline' : p.lastIngest ? `Last ingestion ${timeAgo(p.lastIngest)} · ${new Date(p.lastIngest).toLocaleString()}` : p.status === 'loading' ? 'Loading news status…' : 'No ingestion has completed yet'}
        </div>
      </div>
      </>}
    </section>
  );
}

export function StatsBar({ stats, centerX, compact }: { stats: Stats | null; centerX: number; compact: boolean }) {
  const v = (n: number | undefined) => (n === undefined ? '—' : n.toLocaleString());
  return (
    <div className={`stats-bar glass${compact ? ' compact' : ''}`} style={{ left: centerX }} role="status" aria-label="Coverage statistics">
      <div className="stat"><Globe2 size={30} className="text-[#9fb6ff]" /><div><div className="v">{v(stats?.countries_with_news)}</div><div className="l">Countries with news (7d)</div></div></div>
      <div className="stat"><Newspaper size={30} className="text-[#9fb6ff]" /><div><div className="v">{v(stats?.articles_24h)}</div><div className="l">Articles, last 24h</div></div></div>
      <div className="stat stat-domains"><span className="flex -space-x-1 text-[#9fb6ff]">{(['air', 'sea', 'cyber_ai'] as const).map((k) => { const I = DOMAIN_ICON[k]; return <I key={k} size={18} />; })}</span><div><div className="v">5</div><div className="l">Domains<br /><span className="text-[11px]">Air · Land · Sea · Space · Cyber &amp; AI</span></div></div></div>
      <div className="stat"><Radio size={28} className="text-[#9fb6ff]" /><div><div className="v">{stats ? `${stats.sources_active}/${stats.sources_total}` : '—'}</div><div className="l">Sources reporting</div></div></div>
    </div>
  );
}

export function Overlay(p: { open: boolean; onClose: () => void; onBack?: () => void; title: string; wide?: boolean; children: React.ReactNode }) {
  useEffect(() => {
    if (!p.open) return;
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') p.onClose(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [p.open, p.onClose]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <AnimatePresence>
      {p.open && (
        <motion.div className="fixed inset-0 z-50 flex items-start justify-center p-3 sm:p-8 bg-[rgba(2,5,12,0.62)]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={(e) => { if (e.target === e.currentTarget) p.onClose(); }}>
          <motion.div role="dialog" aria-modal="true" aria-label={p.title} className={`glass w-full ${p.wide ? 'max-w-[1060px]' : 'max-w-[760px]'} max-h-full flex flex-col`} style={{ background: 'var(--panel-strong)' }} initial={{ y: 24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 16, opacity: 0 }} transition={{ type: 'spring', stiffness: 260, damping: 28 }}>
            <div className="flex items-center gap-3 px-5 py-4 border-b border-[color:var(--line)]">
              {p.onBack && <button className="nav-btn" style={{ height: 36 }} onClick={p.onBack} aria-label="Back"><ArrowLeft size={18} /> Back</button>}
              <h2 className="glass-title m-0 flex-1 text-[20px]">{p.title}</h2>
              <button className="nav-btn" style={{ height: 36 }} onClick={p.onClose} aria-label="Close"><X size={20} /></button>
            </div>
            <div className="scroll-y flex-1 min-h-0">{p.children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
