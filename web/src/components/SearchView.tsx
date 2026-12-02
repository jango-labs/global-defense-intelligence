import { useEffect, useMemo, useState } from 'react';
import { Search as SearchIcon, ExternalLink, Inbox, ServerCrash } from 'lucide-react';
import { ApiError, DOMAINS, flagEmoji, timeAgo, type Article, type DomainKey, type EntitySummary, type Page, type SourceInfo, api, intel } from '../lib/api';
import { EmptyNote } from './Panels';

const PRESETS = [{ k: '1', l: 'Today' }, { k: '7', l: 'Last 7 days' }, { k: '30', l: 'Last 30 days' }, { k: '90', l: 'Last 90 days' }, { k: 'all', l: 'All time' }, { k: 'custom', l: 'Custom range' }];
const REGIONS = [['', 'All regions'], ['NORTH_AMERICA', 'North America'], ['EUROPE_NATO', 'Europe & NATO'], ['ASIA_PACIFIC', 'Asia-Pacific'], ['MIDDLE_EAST', 'Middle East'], ['AFRICA', 'Africa'], ['LATIN_AMERICA', 'Latin America']];
const LIMIT = 20;

export function SearchView(p: { seed: string; onPickArticle: (a: Article) => void; onOpenEntity: (id: number) => void }) {
  const [ents, setEnts] = useState<EntitySummary[]>([]);
  const [q, setQ] = useState(p.seed);
  const [submitted, setSubmitted] = useState(p.seed);
  const [domain, setDomain] = useState<DomainKey | ''>('');
  const [region, setRegion] = useState('');
  const [country, setCountry] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [preset, setPreset] = useState('30');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sort, setSort] = useState<'latest' | 'relevance'>('latest');
  const [sources, setSources] = useState<SourceInfo[]>([]);
  const [res, setRes] = useState<Page<Article> | null>(null);
  const [items, setItems] = useState<Article[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => { api.sources().then(setSources).catch(() => setSources([])); }, []);
  const params = useMemo(() => {
    const o: Record<string, string> = { sort };
    if (submitted) o.q = submitted;
    if (domain) o.domain = domain;
    if (region) o.region = region;
    if (country) o.country = country.toUpperCase();
    if (sourceId) o.source_id = sourceId;
    if (preset === 'custom') { if (from) o.since = new Date(from).toISOString(); if (to) o.until = new Date(to + 'T23:59:59').toISOString(); }
    else if (preset !== 'all') o.since = new Date(Date.now() - Number(preset) * 86400000).toISOString();
    return o;
  }, [submitted, domain, region, country, sourceId, preset, from, to, sort]);

  const run = async (offset: number) => {
    setLoading(true); setErr(null);
    try {
      const u = new URLSearchParams({ ...params, offset: String(offset), limit: String(LIMIT) });
      const r = await fetch(`/api/search?${u}`).catch(() => { throw new ApiError(0, 'The intelligence service is not reachable.'); });
      if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => ({}))).detail ?? `Search failed (${r.status})`);
      const pg = (await r.json()) as Page<Article>;
      setRes(pg); setItems(offset ? [...items, ...pg.items] : pg.items);
    } catch (e) { setErr((e as ApiError).message); }
    setLoading(false);
  };
  useEffect(() => { run(0); }, [params]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!submitted || submitted.length < 2) { setEnts([]); return; }
    const ac = new AbortController();
    intel.entities(submitted, undefined, 8, ac.signal).then(setEnts).catch(() => setEnts([]));
    return () => ac.abort();
  }, [submitted]);

  return (
    <div className="p-5">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setSubmitted(q.trim()); }} role="search">
        <div className="relative flex-1">
          <SearchIcon size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-[color:var(--muted)]" />
          <input autoFocus className="ctl w-full" style={{ height: 44, fontSize: 15, paddingLeft: 40 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Keywords, contractors, programs, platforms, agencies…" aria-label="Search query" />
        </div>
        <button className="briefing-btn" style={{ height: 44, fontSize: 15 }} type="submit">Search</button>
      </form>
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 mt-3 text-[11px] text-[color:var(--muted)]">
        <label>Date<select className="ctl w-full mt-1" value={preset} onChange={(e) => setPreset(e.target.value)}>{PRESETS.map((x) => <option key={x.k} value={x.k}>{x.l}</option>)}</select></label>
        {preset === 'custom' && <label>From<input type="date" className="ctl w-full mt-1" value={from} onChange={(e) => setFrom(e.target.value)} /></label>}
        {preset === 'custom' && <label>To<input type="date" className="ctl w-full mt-1" value={to} onChange={(e) => setTo(e.target.value)} /></label>}
        <label>Domain<select className="ctl w-full mt-1" value={domain} onChange={(e) => setDomain(e.target.value as DomainKey | '')}><option value="">All domains</option>{DOMAINS.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}</select></label>
        <label>Region<select className="ctl w-full mt-1" value={region} onChange={(e) => setRegion(e.target.value)}>{REGIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <label>Country (ISO)<input className="ctl w-full mt-1" maxLength={2} value={country} onChange={(e) => setCountry(e.target.value.replace(/[^a-z]/gi, ''))} placeholder="e.g. FR" /></label>
        <label>Source<select className="ctl w-full mt-1" value={sourceId} onChange={(e) => setSourceId(e.target.value)}><option value="">All sources</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label>Sort<select className="ctl w-full mt-1" value={sort} onChange={(e) => setSort(e.target.value as 'latest' | 'relevance')}><option value="latest">Latest</option><option value="relevance">Relevance</option></select></label>
      </div>
      {ents.length > 0 && (
        <div className="mt-4">
          <div className="text-[11px] uppercase tracking-wider text-[#9fb6ff] mb-1.5">Organisations, programs &amp; platforms</div>
          <div className="kchips">{ents.map((e) => <button key={e.id} className={`kchip ${e.kind}`} onClick={() => p.onOpenEntity(e.id)} title={`${e.kind} · ${e.article_count} articles`}>{e.name} <b>{e.article_count}</b></button>)}</div>
        </div>
      )}
      <div className="text-[12.5px] text-[color:var(--muted)] mt-4 mb-2">{res ? `${res.total.toLocaleString()} matching article${res.total === 1 ? '' : 's'}` : loading ? 'Searching…' : ''}</div>
      {err && <EmptyNote icon={<ServerCrash size={18} />} title="Search unavailable" body={err} />}
      {!err && res && res.total === 0 && <EmptyNote icon={<Inbox size={18} />} title="No matching articles" body="Try a broader date range or fewer filters." />}
      <div className="flex flex-col">
        {items.map((a) => {
          const prim = a.countries.find((c) => c.role === 'primary');
          return (
            <div key={a.id} className="grid grid-cols-[28px_1fr_auto] gap-3 py-3 border-b border-[rgba(120,150,255,0.1)]">
              <span className="flag">{prim ? flagEmoji(prim.iso2) : '🌐'}</span>
              <div className="min-w-0">
                <a href={a.url} target="_blank" rel="noopener noreferrer" className="no-underline hover:underline text-[15px] font-semibold leading-snug">{a.title} <ExternalLink size={12} className="inline opacity-60" /></a>
                <div className="text-[12px] text-[color:var(--muted)] mt-1 flex flex-wrap gap-x-2 gap-y-1 items-center">
                  <span>{a.source.name}</span><span>·</span><span>{new Date(a.published_at).toLocaleString()}</span>
                  {a.source.kind === 'official' && <span className="chip official">Official</span>}
                  {a.domains.map((d) => <span key={d} className="chip">{DOMAINS.find((x) => x.key === d)?.label}</span>)}
                  {a.countries.slice(0, 5).map((c) => <span key={c.iso2} className="chip">{flagEmoji(c.iso2)} {c.iso2}</span>)}
                </div>
                {a.summary && <p className="text-[13px] text-[#c9d3ef] mt-1.5 mb-0 clamp2">{a.summary}</p>}
              </div>
              <div className="flex flex-col items-end gap-2">
                <span className="text-[12px] text-[color:var(--muted)] whitespace-nowrap">{timeAgo(a.published_at)}</span>
                {prim && <button className="nav-btn text-[12px]" style={{ height: 28 }} onClick={() => p.onPickArticle(a)}>Show on globe</button>}
              </div>
            </div>
          );
        })}
      </div>
      {res?.has_more && <button className="more-btn mt-4" disabled={loading} onClick={() => run(items.length)}>{loading ? 'Loading…' : 'Load more results'}</button>}
    </div>
  );
}
