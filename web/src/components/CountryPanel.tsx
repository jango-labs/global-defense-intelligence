import { useEffect, useMemo, useRef, useState } from 'react';
import { MarketSection } from './MarketSection';
import { motion, useDragControls } from 'framer-motion';
import { X, ArrowRight, ArrowLeft, ExternalLink, SlidersHorizontal, ServerCrash, Inbox, Landmark, Newspaper, History, Network, Eye } from 'lucide-react';
import { api, intel, flagEmoji, timeAgo, DOMAINS, type Article, type CountrySummary, type DomainKey, type GraphData, type SourceInfo, ApiError } from '../lib/api';
import type { Period } from './Timeline';
import { StatusBadge } from './EntityProfile';
import { DOMAIN_ICON } from './icons';
import { EmptyNote } from './Panels';

const RANGES = [
  { key: '1', label: 'Last 24 hours', days: 1 },
  { key: '7', label: 'Last 7 days', days: 7 },
  { key: '30', label: 'Last 30 days', days: 30 },
  { key: '90', label: 'Last 90 days', days: 90 },
  { key: 'all', label: 'All stored', days: 0 },
];
const FIRST = 3, MORE = 10;

export interface CountryPanelProps {
  iso2: string;
  name: string;
  pinnedArticleId: number | null;
  onClose: () => void;
  onSwitchCountry: (iso2: string) => void;
  reducedMotion: boolean;
  compact: boolean;
  period?: Period | null;      // historical timeline frame: show that period's reporting instead of current
  onOpenEntity: (id: number) => void;
  onOpenGraph: (iso2: string) => void;
  onWatch?: (iso2: string, name: string) => void;
}

export function CountryPanel(p: CountryPanelProps) {
  const [summary, setSummary] = useState<CountrySummary | null>(null);
  const [sumErr, setSumErr] = useState<string | null>(null);
  const [domain, setDomain] = useState<DomainKey | null>(null);
  const [range, setRange] = useState('7');
  const [sourceId, setSourceId] = useState<number | null>(null);
  const [sort, setSort] = useState<'latest' | 'relevance'>('latest');
  const [showFilters, setShowFilters] = useState(false);
  const [sources, setSources] = useState<SourceInfo[]>([]);
  const [items, setItems] = useState<Article[] | null>(null);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [listErr, setListErr] = useState<string | null>(null);
  const [pinned, setPinned] = useState<Article | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setDomain(null); setSummary(null); setSumErr(null); scrollRef.current?.scrollTo({ top: 0 }); }, [p.iso2]);
  useEffect(() => {
    const ac = new AbortController();
    api.country(p.iso2, ac.signal, p.period ?? undefined).then(setSummary).catch((e) => { if (e.name !== 'AbortError') setSumErr((e as ApiError).message); });
    return () => ac.abort();
  }, [p.iso2, p.period?.until]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.sources().then(setSources).catch(() => setSources([])); }, []);
  useEffect(() => {
    if (p.pinnedArticleId == null) { setPinned(null); return; }
    const ac = new AbortController();
    api.article(p.pinnedArticleId, ac.signal).then(setPinned).catch(() => setPinned(null));
    return () => ac.abort();
  }, [p.pinnedArticleId]);

  const since = useMemo(() => { if (p.period) return p.period.since; const r = RANGES.find((x) => x.key === range)!; return r.days ? new Date(Date.now() - r.days * 86400000).toISOString() : undefined; }, [range, p.period]);
  const until = p.period?.until;
  const query = { domain, since, until, source_id: sourceId, sort } as const;
  useEffect(() => {
    const ac = new AbortController();
    setItems(null); setListErr(null);
    api.countryArticles(p.iso2, { ...query, offset: 0, limit: FIRST }, ac.signal)
      .then((r) => { setItems(r.items); setTotal(r.total); setHasMore(r.has_more); })
      .catch((e) => { if (e.name !== 'AbortError') setListErr((e as ApiError).message); });
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.iso2, domain, since, until, sourceId, sort]);

  const loadMore = async () => {
    if (!items) return;
    setLoadingMore(true);
    try {
      const r = await api.countryArticles(p.iso2, { ...query, offset: items.length, limit: MORE });
      setItems([...items, ...r.items]); setHasMore(r.has_more); setTotal(r.total);
    } catch (e) { setListErr((e as ApiError).message); }
    setLoadingMore(false);
  };

  const domainLabel = domain ? DOMAINS.find((d) => d.key === domain)!.label : null;
  const countOf = (k: DomainKey) => summary?.domains.find((d) => d.key === k)?.count;
  const offline = !!sumErr && !summary;

  const drag = useDragControls();
  const [expanded, setExpanded] = useState(false);
  useEffect(() => setExpanded(false), [p.iso2]);
  const exitT = { duration: p.reducedMotion ? 0 : 0.22, ease: 'easeIn' as const };
  const motionProps = p.compact
    ? { initial: { y: '100%' }, animate: { y: 0 }, exit: { y: '100%', transition: exitT } }
    : { initial: { x: 520, opacity: 0 }, animate: { x: 0, opacity: 1 }, exit: { x: 520, opacity: 0, transition: exitT } };

  return (
    <motion.aside className={`country-panel glass${expanded ? ' expanded' : ''}`} aria-label={`${p.name} defense news`} {...motionProps}
      transition={p.reducedMotion ? { duration: 0 } : { type: 'spring', stiffness: 260, damping: 32 }}
      {...(p.compact ? {
        drag: 'y' as const, dragControls: drag, dragListener: false, dragConstraints: { top: 0, bottom: 0 }, dragElastic: { top: 0.08, bottom: 0.7 },
        onDragEnd: (_: unknown, info: { offset: { y: number }; velocity: { y: number } }) => {
          if (info.offset.y > 110 || info.velocity.y > 700) { if (expanded) setExpanded(false); else p.onClose(); }
          else if (info.offset.y < -60 || info.velocity.y < -600) setExpanded(true);
        },
      } : {})}>
      {p.compact && (
        <button className="sheet-handle" onPointerDown={(e) => drag.start(e)} onClick={() => setExpanded((v) => !v)} aria-label={expanded ? 'Collapse panel' : 'Expand panel'}>
          <span />
        </button>
      )}
      <div className="flex items-center gap-4 px-5 pt-4 pb-3 border-b border-[rgba(120,150,255,0.14)]">
        <span className="text-[38px] leading-none" aria-hidden>{flagEmoji(p.iso2)}</span>
        <div className="flex-1 min-w-0">
          <h2 className="display text-[30px] font-bold m-0 leading-none truncate">{p.name}</h2>
          <div className="text-[12.5px] text-[color:var(--muted)] mt-1.5">
            {summary ? <>{summary.total_recent} article{summary.total_recent === 1 ? '' : 's'} in {summary.window_days} days · updated {timeAgo(summary.last_published_at)}</> : offline ? 'News service offline' : 'Loading…'}
          </div>
        </div>
        <button className="nav-btn" style={{ height: 40 }} onClick={p.onClose} aria-label="Close country panel"><X size={24} /></button>
      </div>

      <div ref={scrollRef} className="scroll-y panel-scroll flex-1 min-h-0 px-4 pb-5">
        <div className="flex items-center justify-between mt-3 mb-2">
          <h3 className="display text-[19px] font-semibold m-0">Defense News by Domain</h3>
          {domain && <button className="nav-btn text-[13px]" style={{ height: 30 }} onClick={() => setDomain(null)}><ArrowLeft size={15} /> All domains</button>}
        </div>
        <div className="domain-row" role="group" aria-label="Defense domains">
          {DOMAINS.map((d, i) => {
            const I = DOMAIN_ICON[d.key];
            const c = countOf(d.key);
            return (
              <motion.button key={d.key} className="domain-btn" data-domain={d.key} aria-pressed={domain === d.key} data-empty={c === 0}
                initial={p.reducedMotion ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 * i, duration: 0.32, ease: 'easeOut' }}
                onClick={() => setDomain(domain === d.key ? null : d.key)} aria-label={`${d.label}${c !== undefined ? `, ${c} articles` : ''}`}>
                <span className="dicon"><I size={26} /></span>
                <span className="label">{d.label}</span>
                <span className="count" aria-hidden>{c === undefined ? '' : c === 0 ? '—' : c}</span>
              </motion.button>
            );
          })}
        </div>

        {p.period && <div className="period-note"><History size={14} /> Timeline period: <b>{p.period.label}</b> — counts and articles below are from this period only.</div>}
        {p.onWatch && <div className="watch-row"><button className="nav-btn watch-btn" onClick={() => p.onWatch!(p.iso2, p.name)}><Eye size={14} /> Watch {p.name}</button><span className="kmeta">Alerts for new procurement and reporting</span></div>}
        <MarketSection iso2={p.iso2} name={p.name} />
        <Organisations iso2={p.iso2} name={p.name} onOpenEntity={p.onOpenEntity} onOpenGraph={p.onOpenGraph} />

        {pinned && (
          <div className="mt-4">
            <div className="text-[12px] uppercase tracking-wider text-[color:var(--gold)] mb-1.5">Selected from the global feed</div>
            <ArticleCard a={pinned} countryIso={p.iso2} onSwitchCountry={p.onSwitchCountry} onOpenEntity={p.onOpenEntity} />
          </div>
        )}

        <div className="flex items-center gap-2 mt-4 mb-2">
          <h3 className="display text-[19px] font-semibold m-0 flex-1 truncate">Latest {domainLabel ?? 'Defense'} News — {p.name}</h3>
          <button className="nav-btn text-[13px]" style={{ height: 30 }} onClick={() => setShowFilters((v) => !v)} aria-expanded={showFilters}><SlidersHorizontal size={15} /> Filters</button>
        </div>
        {showFilters && (
          <div className="grid grid-cols-3 gap-2 mb-3">
            {p.period ? <div className="text-[11px] text-[color:var(--muted)]">Date range<div className="ctl w-full mt-1 flex items-center">{p.period.label}</div></div> : <label className="text-[11px] text-[color:var(--muted)]">Date range<select className="ctl w-full mt-1" value={range} onChange={(e) => setRange(e.target.value)}>{RANGES.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select></label>}
            <label className="text-[11px] text-[color:var(--muted)]">Source<select className="ctl w-full mt-1" value={sourceId ?? ''} onChange={(e) => setSourceId(e.target.value ? Number(e.target.value) : null)}><option value="">All sources</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
            <label className="text-[11px] text-[color:var(--muted)]">Sort<select className="ctl w-full mt-1" value={sort} onChange={(e) => setSort(e.target.value as 'latest' | 'relevance')}><option value="latest">Latest</option><option value="relevance">Relevance</option></select></label>
          </div>
        )}

        <div className="flex flex-col gap-3" aria-live="polite">
          {listErr && <EmptyNote icon={<ServerCrash size={18} />} title="News unavailable" body={listErr} />}
          {!listErr && items === null && [0, 1, 2].map((i) => <div key={i} className="skeleton h-[112px]" />)}
          {!listErr && items?.length === 0 && (
            <EmptyNote icon={<Inbox size={18} />} title={`No ${domainLabel ? domainLabel + ' ' : ''}reporting for ${p.name}`} body={`No stored article matches this country${domainLabel ? ' and domain' : ''} in the selected period. Nothing is shown rather than unrelated or invented content.`} />
          )}
          {items?.filter((a) => a.id !== pinned?.id).map((a) => <ArticleCard key={a.id} a={a} countryIso={p.iso2} onSwitchCountry={p.onSwitchCountry} onOpenEntity={p.onOpenEntity} />)}
        </div>
        {/* in the scroll flow (not a fixed footer) so it can never cover an article */}
        {items && items.length > 0 && (hasMore ? (
          <button className="more-btn mt-4" disabled={loadingMore} onClick={loadMore}>
            {loadingMore ? 'Loading…' : <>More {domainLabel ?? ''} News for {p.name} <span className="text-[13px] opacity-70">({total - items.length} more)</span> <ArrowRight size={18} /></>}
          </button>
        ) : <p className="list-end">All {total} matching article{total === 1 ? '' : 's'} shown</p>)}
      </div>
    </motion.aside>
  );
}

const DOMAIN_TINT: Record<string, string> = { air: 'air', land: 'land', sea: 'sea', space: 'space', cyber_ai: 'cyber' };

function Thumb({ a }: { a: Article }) {
  const [ok, setOk] = useState(true);
  const dk = a.domains[0];
  const I = DOMAIN_ICON[dk ?? 'air'];
  if (a.image_url && ok) {
    return <div className="thumb"><img src={a.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setOk(false)} /></div>;
  }
  // designed placeholder: domain tint + line icon + source monogram (no stock or invented imagery)
  const mono = a.source.name.replace(/^The /, '').split(/[\s—-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
  return (
    <div className={`thumb ph ${dk ? DOMAIN_TINT[dk] : 'none'}`} aria-hidden>
      <span className="ph-grid" />
      {dk ? <I size={34} /> : <Newspaper size={30} />}
      <span className="ph-mono">{mono}</span>
    </div>
  );
}

function ArticleCard({ a, countryIso, onSwitchCountry, onOpenEntity }: { a: Article; countryIso: string; onSwitchCountry: (iso2: string) => void; onOpenEntity: (id: number) => void }) {
  const others = a.countries.filter((c) => c.iso2 !== countryIso);
  return (
    <article className="article">
      <Thumb a={a} />
      <div className="min-w-0 flex flex-col">
        <div className="art-meta">
          <span className="src">{a.source.name}</span>
          {a.source.kind === 'official' && <span className="chip official"><Landmark size={11} className="inline -mt-0.5" /> Official</span>}
          <span className="dot" aria-hidden>·</span>
          <time dateTime={a.published_at} title={new Date(a.published_at).toLocaleString()}>{timeAgo(a.published_at)}</time>
        </div>
        <a href={a.url} target="_blank" rel="noopener noreferrer" className="art-title">
          <h4 className="clamp3 m-0">{a.title}</h4>
        </a>
        {a.summary && (
          <p className="art-summary clamp3">
            <span className="sumlabel">{a.summary_kind === 'ai' ? 'AI summary' : 'Publisher excerpt'}</span>{a.summary}
          </p>
        )}
        {a.entities && a.entities.length > 0 && (
          <div className="art-ents" aria-label="Organisations and systems named">
            {a.entities.filter((e) => ['contractor', 'program', 'platform'].includes(e.kind)).slice(0, 4).map((e) => (
              <button key={e.id} className={`kchip ${e.kind} sm`} onClick={() => onOpenEntity(e.id)} title={`Open ${e.kind} profile`}>{e.name}</button>))}
          </div>
        )}
        <div className="art-foot">
          {a.domains.map((d) => <span key={d} className={`chip dchip ${DOMAIN_TINT[d]}`}>{DOMAINS.find((x) => x.key === d)?.label}</span>)}
          {a.classification_status === 'uncertain' && <span className="chip" title="The classifier could not establish country or domain confidently">Uncertain</span>}
          {others.slice(0, 3).map((c) => <button key={c.iso2} className="chip cchip" onClick={() => onSwitchCountry(c.iso2)} title={c.role === 'primary' ? `Primary country: ${c.name}` : `Also mentioned: ${c.name}`}>{flagEmoji(c.iso2)} {c.name}{c.role === 'primary' ? ' ★' : ''}</button>)}
          <a className="read" href={a.url} target="_blank" rel="noopener noreferrer" aria-label={`Read at ${a.source.name}`}>Read at source <ExternalLink size={12} /></a>
        </div>
      </div>
    </article>
  );
}

/** Country -> organisation navigation: organisations named in this country's coverage, and evidence-backed relationships
 *  involving the country (e.g. procurement), from the knowledge graph. */
function Organisations({ iso2, name, onOpenEntity, onOpenGraph }: { iso2: string; name: string; onOpenEntity: (id: number) => void; onOpenGraph: (iso2: string) => void }) {
  const [g, setG] = useState<GraphData | null>(null);
  useEffect(() => { const ac = new AbortController(); intel.graph({ country: iso2, comentions: true }, ac.signal).then(setG).catch(() => setG(null)); return () => ac.abort(); }, [iso2]);
  if (!g) return null;
  const center = `c:${iso2}`;
  const rels = g.edges.filter((e) => e.type === 'relationship');
  const co = g.edges.filter((e) => e.type === 'co_mention').map((e) => ({ e, n: g.nodes.find((x) => x.id === (e.source === center ? e.target : e.source))! }))
    .filter((x) => x.n && x.n.kind !== 'service' && x.n.kind !== 'agency').slice(0, 8);
  if (!rels.length && !co.length) return null;
  return (
    <div className="orgs">
      <div className="orgs-head"><span>Organisations in {name}'s coverage</span><button className="nav-btn" style={{ height: 26, fontSize: 12 }} onClick={() => onOpenGraph(iso2)}><Network size={13} /> Graph</button></div>
      {rels.length > 0 && <ul className="orgs-rels">{rels.slice(0, 4).map((e) => { const other = g.nodes.find((x) => x.id === (e.source === center ? e.target : e.source))!; return (
        <li key={e.id}><StatusBadge s={e.status!} /> {e.source === center ? `${name} ${e.label}` : `${other.name} ${e.label} ${name}`} {e.source === center && other.type === 'entity' &&
          <button className={`kchip ${other.kind} sm`} onClick={() => onOpenEntity(other.entity_id!)}>{other.name}</button>}
          {e.source !== center && other.type === 'entity' && <button className={`kchip ${other.kind} sm`} onClick={() => onOpenEntity(other.entity_id!)}>profile</button>}</li>); })}</ul>}
      {co.length > 0 && <div className="kchips">{co.map(({ e, n }) => <button key={e.id} className={`kchip ${n.kind} sm`} onClick={() => onOpenEntity(n.entity_id!)} title={e.label}>{n.name} <b>{e.articles}</b></button>)}</div>}
    </div>
  );
}
