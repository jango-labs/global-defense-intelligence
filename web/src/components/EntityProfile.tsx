// Contractor / programme / platform profile. Evidence-first: typed relationships and contracts show status and supporting
// sentences; co-mentions and coverage are labelled as such and never presented as relationships.
import { useEffect, useState } from 'react';
import { Building2, Eye, Globe2, Network, ExternalLink, ChevronDown, Info, ServerCrash, Landmark } from 'lucide-react';
import { ApiError, flagEmoji, intel, timeAgo, type Article, type EntityProfile as Profile, type NodeRef, type RelationshipDetail, type RelOut } from '../lib/api';
import { EmptyNote } from './Panels';

const KIND_LABEL: Record<string, string> = { contractor: 'Defense contractor', agency: 'Government agency', service: 'Military organisation', program: 'Defense program',
  platform: 'Weapons platform / system', technology: 'Technology', contract_vehicle: 'Contract vehicle' };
export const STATUS_HELP: Record<string, string> = {
  confirmed: 'Announced by an official government source', reported: 'Stated as having happened in journalism', anticipated: 'Expected, planned or competing — not announced',
  reference: 'Curated reference data (public corporate information), not from articles',
  inferred: 'Inferred from name similarity only (e.g. a business unit of the same name) — not verified',
};
export const VERIF_HELP: Record<string, string> = { official: 'Evidence from an official source', corroborated: 'Supported by two or more independent sources',
  'single-source': 'Supported by one source', reference: 'Curated reference', 'name-match': 'Name match only, not verified' };

export function StatusBadge({ s }: { s: string }) { return <span className={`kgs ${s}`} title={STATUS_HELP[s]}>{s}</span>; }

export interface NavHandlers { openEntity: (id: number) => void; openCountry: (iso2: string) => void; openGraph: (p: { entity?: number; country?: string }) => void;
  showOnGlobe: (id: number, name: string) => void; watchItem?: (it: { target_type: 'entity' | 'country'; target_ref: string; label: string }) => void }

function NodeChip({ n, nav }: { n: NodeRef; nav: NavHandlers }) {
  return n.type === 'country'
    ? <button className="kchip country" onClick={() => nav.openCountry(n.iso2!)} title="Show on the globe">{flagEmoji(n.iso2!)} {n.name}</button>
    : <button className={`kchip ${n.kind}`} onClick={() => nav.openEntity(n.id!)} title={KIND_LABEL[n.kind ?? '']}>{n.name}</button>;
}

function RelRow({ r, nav }: { r: RelOut; nav: NavHandlers }) {
  const [open, setOpen] = useState(false);
  const [ev, setEv] = useState<RelationshipDetail | null>(null);
  useEffect(() => { if (open && !ev) intel.relationship(r.id).then(setEv).catch(() => setEv(null)); }, [open, ev, r.id]);
  return (
    <li className="krel">
      <div className="krel-row">
        <span className="kpred">{r.direction === 'out' ? r.label : `← ${r.label}`}</span>
        <NodeChip n={r.other} nav={nav} />
        <StatusBadge s={r.status} />
        <span className="kmeta" title={VERIF_HELP[r.verification]}>{r.verification} · {r.evidence_count} evidence · conf {r.confidence.toFixed(2)}</span>
        <button className="kev-btn" onClick={() => setOpen((v) => !v)} aria-expanded={open}>Evidence <ChevronDown size={13} className={open ? 'rotate-180' : ''} /></button>
      </div>
      {open && (
        <ul className="kev">
          {!ev && <li className="skeleton h-6" />}
          {ev?.evidence.map((e, i) => (
            <li key={i}>
              {e.sentence ? <q>{e.sentence}</q> : <i>{e.source.name}</i>}
              <span className="kmeta"> — {e.source.name}{e.source.kind === 'official' ? ' (official)' : ''}{e.observed_at ? `, ${new Date(e.observed_at).toLocaleDateString()}` : ''} · rule: {e.method}</span>
              {e.article && <a href={e.article.url} target="_blank" rel="noopener noreferrer"> source <ExternalLink size={11} className="inline" /></a>}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function EntityProfileView({ id, nav }: { id: number; nav: NavHandlers }) {
  const [p, setP] = useState<Profile | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [news, setNews] = useState<Article[]>([]);
  const [newsTotal, setNewsTotal] = useState(0);
  useEffect(() => {
    const ac = new AbortController();
    setP(null); setErr(null); setNews([]);
    intel.entity(id, ac.signal).then(setP).catch((e) => { if (e.name !== 'AbortError') setErr((e as ApiError).message); });
    intel.entityArticles(id, 0, 8, ac.signal).then((r) => { setNews(r.items); setNewsTotal(r.total); }).catch(() => {});
    return () => ac.abort();
  }, [id]);
  const more = () => intel.entityArticles(id, news.length, 10).then((r) => { setNews([...news, ...r.items]); setNewsTotal(r.total); });

  if (err) return <div className="p-5"><EmptyNote icon={<ServerCrash size={18} />} title="Profile unavailable" body={err} /></div>;
  if (!p) return <div className="p-5 flex flex-col gap-3">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-14" />)}</div>;
  const groups: [string, (r: RelOut) => boolean][] = [
    ['Contracts & customers', (r) => ['contracted_by', 'supplies', 'procures'].includes(r.predicate)],
    ['Programs & platforms', (r) => ['works_on', 'develops'].includes(r.predicate)],
    ['Partnerships', (r) => r.predicate === 'partners_with'],
  ];
  const maxAct = Math.max(1, ...p.activity.map((a) => a.articles));
  const byStatus = (s: string) => p.contracts.filter((c) => c.status === s);
  return (
    <div className="kprof">
      <header className="khead">
        <div className="kkind"><Building2 size={14} /> {KIND_LABEL[p.kind]}{p.origin === 'extracted' && <span className="kgs extracted" title="Discovered from a company name with a legal suffix in an article; not in the reference list">auto-discovered</span>}</div>
        <h2>{p.name}</h2>
        {p.aliases.length > 0 && <div className="kalias">Also known as: {p.aliases.join(' · ')}</div>}
        <div className="kfacts">
          {p.hq && <span className="kfact">HQ: <button className="kchip country" onClick={() => nav.openCountry(p.hq!.iso2)}>{flagEmoji(p.hq.iso2)} {p.hq.name}</button><span className="kgs reference" title={p.hq.basis}>reference</span></span>}
          {!p.hq && p.kind === 'contractor' && <span className="kfact muted">HQ: not verified</span>}
          {p.parent && <span className="kfact">Part of <button className="kchip contractor" onClick={() => nav.openEntity(p.parent!.id)}>{p.parent.name}</button></span>}
          {p.subsidiaries.length > 0 && <span className="kfact">Units: {p.subsidiaries.map((x) => <button key={x.id} className="kchip contractor" onClick={() => nav.openEntity(x.id)}>{x.name}</button>)}</span>}
          <span className="kfact muted">{p.article_count} article{p.article_count === 1 ? '' : 's'}{p.last_seen ? ` · last seen ${timeAgo(p.last_seen)}` : ''}</span>
        </div>
        <div className="kactions">
          <button className="briefing-btn" style={{ height: 36, fontSize: 13 }} onClick={() => nav.showOnGlobe(p.id, p.name)}><Globe2 size={16} /> Geographic activity on globe</button>
          {nav.watchItem && <button className="nav-btn watch-btn" style={{ height: 36 }} onClick={() => nav.watchItem!({ target_type: 'entity', target_ref: String(p.id), label: p.name })}><Eye size={16} /> Watch</button>}
          <button className="nav-btn" onClick={() => nav.openGraph({ entity: p.id })}><Network size={17} /> Explore connections</button>
        </div>
      </header>

      <section className="ksec">
        <h3>Relationships <span className="khint" title={p.notes}><Info size={13} /> evidence-backed only</span></h3>
        {p.relationships.length === 0 && <p className="bnone">No relationship has been stated explicitly in the stored reporting yet. Co-mentions are listed separately below.</p>}
        {groups.map(([title, f]) => { const rs = p.relationships.filter(f); return rs.length ? (
          <div key={title}><h4>{title}</h4><ul className="krels">{rs.map((r) => <RelRow key={r.id} r={r} nav={nav} />)}</ul></div>) : null; })}
      </section>

      <section className="ksec">
        <h3>Contracts & procurement</h3>
        {p.contracts.length === 0 && <p className="bnone">No contract or procurement announcement involving {p.name} has been extracted from the stored reporting.</p>}
        {(['confirmed', 'reported', 'anticipated'] as const).map((st) => byStatus(st).length ? (
          <div key={st}><h4><StatusBadge s={st} /> {st === 'confirmed' ? 'Confirmed by official sources' : st === 'reported' ? 'Reported awards and orders' : 'Anticipated (not announced)'}</h4>
            <ul className="kcontracts">{byStatus(st).map((c) => (
              <li key={c.id}>
                <div className="kc-line">
                  {c.contractor && <NodeChip n={c.contractor} nav={nav} />}
                  {c.kind === 'award' ? <span className="kpred">contract from</span> : <span className="kpred">order by</span>}
                  {c.customer ? <NodeChip n={c.customer} nav={nav} /> : <span className="kmeta">customer not stated</span>}
                  {c.item && <><span className="kpred">for</span><NodeChip n={c.item} nav={nav} /></>}
                  {c.value_text && <span className="kval">{c.value_text}</span>}
                  <span className="kmeta">{new Date(c.announced_at).toLocaleDateString()}</span>
                </div>
                <q className="ksent">{c.sentence}</q> <a href={c.article.url} target="_blank" rel="noopener noreferrer" className="kmeta">{c.article.source} <ExternalLink size={11} className="inline" /></a>
              </li>))}</ul></div>) : null)}
      </section>

      <div className="kgrid">
        <section className="ksec">
          <h3>Related countries</h3>
          {p.countries.typed.length > 0 && <><h4>Customers / supply relationships</h4><div className="kchips">{p.countries.typed.map((c) => <span key={c.iso2} className="kwrap"><button className="kchip country" onClick={() => nav.openCountry(c.iso2)}>{flagEmoji(c.iso2)} {c.name}</button><span className="kmeta">{c.basis.join(', ')}</span></span>)}</div></>}
          <h4>Appears in coverage of <span className="khint">(mentions, not relationships)</span></h4>
          {p.countries.coverage.length ? <div className="kchips">{p.countries.coverage.map((c) => <button key={c.iso2} className="kchip country" onClick={() => nav.openCountry(c.iso2)}>{flagEmoji(c.iso2)} {c.name} <b>{c.articles}</b></button>)}</div> : <p className="bnone">None yet.</p>}
        </section>
        <section className="ksec">
          <h3>Programs, platforms & companies</h3>
          <h4>Co-mentioned programs & platforms <span className="khint">(same articles)</span></h4>
          {p.co_mentions.programs_platforms.length ? <div className="kchips">{p.co_mentions.programs_platforms.map((x) => <button key={x.id} className={`kchip ${x.kind}`} onClick={() => nav.openEntity(x.id)}>{x.name} <b>{x.articles}</b></button>)}</div> : <p className="bnone">None.</p>}
          <h4>Co-mentioned organisations <span className="khint">(same articles)</span></h4>
          {p.co_mentions.organisations.length ? <div className="kchips">{p.co_mentions.organisations.map((x) => <button key={x.id} className={`kchip ${x.kind}`} onClick={() => nav.openEntity(x.id)}>{x.name} <b>{x.articles}</b></button>)}</div> : <p className="bnone">None.</p>}
        </section>
      </div>

      <section className="ksec">
        <h3>Historical activity</h3>
        {p.activity.length ? (
          <div className="kact" role="img" aria-label="Articles per week">
            {p.activity.map((a) => <div key={a.week} className="kbar" title={`Week of ${a.week}: ${a.articles} article(s)`}><span style={{ height: `${(a.articles / maxAct) * 100}%` }} /><em>{new Date(a.week + 'T12:00:00Z').toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</em></div>)}
          </div>) : <p className="bnone">No stored articles.</p>}
        <p className="kmeta">Weekly count of stored articles naming {p.name}. History starts when GDI began ingesting (feeds carry recent items only).</p>
      </section>

      <section className="ksec">
        <h3>Recent news <span className="khint">{newsTotal} article{newsTotal === 1 ? '' : 's'}</span></h3>
        <ul className="knews">{news.map((a) => (
          <li key={a.id}>
            <a href={a.url} target="_blank" rel="noopener noreferrer">{a.title} <ExternalLink size={11} className="inline opacity-60" /></a>
            <div className="kmeta">{a.source.name}{a.source.kind === 'official' && <> <Landmark size={10} className="inline" /> official</>} · {timeAgo(a.published_at)}
              {a.countries.filter((c) => c.role === 'primary').map((c) => <button key={c.iso2} className="kchip country sm" onClick={() => nav.openCountry(c.iso2)}>{flagEmoji(c.iso2)} {c.name}</button>)}</div>
          </li>))}</ul>
        {news.length < newsTotal && <button className="nav-btn" onClick={more}>Load more</button>}
      </section>
    </div>
  );
}
