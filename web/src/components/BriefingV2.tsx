// Executive presentation of a v2 briefing: synthesized developments with source attribution, clearly separated from
// analysis and inferred signals. Every statement shows its sources; translated items keep their original headlines.
import { useRef } from 'react';
import { Languages, Landmark, ExternalLink } from 'lucide-react';
import { flagEmoji } from '../lib/api';
import { DOMAIN_ICON } from './icons';
import type { DomainKey } from '../lib/api';

export interface CiteV2 { n: number; article_id: number; title: string; url: string; source: string; published_at: string }
export interface Dev {
  title: string; text: string; cites: number[]; basis: 'reported' | 'confirmed'; countries: string[]; domains: DomainKey[]; type: string;
  sources: string[]; originals: { n: number; title: string; source: string; language: string }[]; translated_from: string | null;
  synthesis: string; untranslated_note?: string | null;
}
export interface Analysis { text: string; cites: number[]; based_on?: number[]; basis: 'analysis' | 'inferred' }
export interface SectionsV2 {
  version: 2; executive: Dev[]; regions: Record<string, Dev[]>; domains: Record<string, Dev[]>; contracts: Dev[]; industry: Dev[];
  implications: Analysis[]; trends: Analysis[]; signals: Analysis[];
  meta: { window_hours: number; candidates: number; developments: number; notes: string[]; synthesis: Record<string, number> };
}
export interface BriefingV2Data {
  briefing_date: string; generated_at: string; window_start: string; window_end: string; generator: string; article_count: number;
  stale: boolean; stale_reason: string | null; sections: SectionsV2; citations: CiteV2[];
}

const REGION: [string, string][] = [['NORTH_AMERICA', 'North America'], ['EUROPE_NATO', 'Europe & NATO'], ['ASIA_PACIFIC', 'Asia-Pacific'], ['MIDDLE_EAST', 'Middle East'], ['AFRICA', 'Africa'], ['LATIN_AMERICA', 'Latin America']];
const DOMAIN: [DomainKey, string][] = [['air', 'Air'], ['land', 'Land'], ['sea', 'Sea'], ['space', 'Space'], ['cyber_ai', 'Cyber & AI']];
const BADGE: Record<string, [string, string]> = {
  reported: ['Reported', 'Stated in the cited reporting'],
  confirmed: ['Confirmed', 'The cited headline states an order, award or signature'],
  analysis: ['Analysis', 'Interpretation of the cited reporting, not a reported fact'],
  inferred: ['Inferred', 'A possible future development suggested by the reporting; not announced'],
};
const Badge = ({ kind }: { kind: string }) => <span className={`bbadge ${kind}`} title={BADGE[kind]?.[1]}>{BADGE[kind]?.[0] ?? kind}</span>;

function Cites({ ns, cites }: { ns: number[]; cites: Map<number, CiteV2> }) {
  return (
    <span className="bcites">
      {ns.map((n) => { const c = cites.get(n); return c ? <a key={n} href={c.url} target="_blank" rel="noopener noreferrer" title={`${c.source} — ${c.title}`}>[{n}]</a> : null; })}
    </span>
  );
}

function DevItem({ d, cites, num, compact }: { d: Dev; cites: Map<number, CiteV2>; num?: number; compact?: boolean }) {
  const foreign = d.originals.filter((o) => o.language && o.language !== 'en');
  return (
    <article className={`bdev${compact ? ' compact' : ''}`}>
      {num !== undefined && <span className="bnum">{num}</span>}
      <div className="min-w-0">
        <div className="bdev-head">
          <h4>{d.title}</h4>
          <Badge kind={d.basis} />
        </div>
        <p className="bdev-text">{d.text}</p>
        <div className="bdev-meta">
          {d.countries.slice(0, 3).map((c) => <span key={c} className="bflag" title={c}>{flagEmoji(c)}</span>)}
          {!compact && d.domains.map((k) => { const I = DOMAIN_ICON[k]; return <span key={k} className="bdom"><I size={13} />{DOMAIN.find((x) => x[0] === k)?.[1]}</span>; })}
          <span className="bsrc">{d.sources.join(' · ')}</span>
          <Cites ns={d.cites} cites={cites} />
        </div>
        {d.translated_from && foreign.length > 0 && (
          <div className="btrans"><Languages size={13} /> Translated from {d.translated_from}. Original: {foreign.map((o) => <q key={o.n} lang={o.language}>{o.title}</q>)}</div>
        )}
        {d.untranslated_note && <div className="btrans warn"><Languages size={13} /> {d.untranslated_note}</div>}
      </div>
    </article>
  );
}

export function BriefingV2({ b }: { b: BriefingV2Data }) {
  const S = b.sections;
  const cites = new Map(b.citations.map((c) => [c.n, c]));
  const root = useRef<HTMLDivElement>(null);
  const go = (id: string) => root.current?.querySelector(`#${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const date = new Date(b.briefing_date + 'T12:00:00');
  const syn = S.meta.synthesis ?? {};
  const toc: [string, string][] = [['b-exec', 'Executive summary'], ['b-regions', 'Regions'], ['b-domains', 'Domains'], ['b-contracts', 'Contracts & procurement'], ['b-analysis', 'Implications & trends'], ['b-sources', 'Sources']];
  return (
    <div ref={root} className="brief">
      <header className="bmast">
        <div className="bkicker">Open-source defense intelligence · Daily briefing</div>
        <h1>{date.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</h1>
        <div className="bmeta">
          Reporting window {new Date(b.window_start).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} – {new Date(b.window_end).toLocaleString(undefined, { timeStyle: 'short' })}
          {' · '}{S.meta.candidates} reports reviewed · {S.executive.length} key developments · {b.article_count} cited sources
        </div>
        <div className="blegend">
          <span><Badge kind="reported" /> fact from cited reporting</span><span><Badge kind="confirmed" /> order/award stated</span>
          <span><Badge kind="analysis" /> interpretation</span><span><Badge kind="inferred" /> possible, not announced</span>
        </div>
        <nav className="btoc" aria-label="Briefing sections">{toc.map(([id, l], i) => <button key={id} onClick={() => go(id)}>{i < 5 ? `${i + 1}. ` : ''}{l}</button>)}</nav>
      </header>

      <section id="b-exec" className="bsec">
        <h2><span>1</span>Executive summary</h2>
        <p className="bintro">The most significant developments of the reporting window. Related reports are combined into one development; sources are listed with each item.</p>
        <div className="bdevs">{S.executive.map((d, i) => <DevItem key={i} d={d} cites={cites} num={i + 1} />)}</div>
      </section>

      <section id="b-regions" className="bsec">
        <h2><span>2</span>Regional intelligence</h2>
        <div className="bgrid">
          {REGION.map(([k, l]) => (
            <div key={k} className="bcard"><h3>{l}</h3>
              {(S.regions[k] ?? []).length ? (S.regions[k] ?? []).map((d, i) => <DevItem key={i} d={d} cites={cites} compact />) : <p className="bnone">No sourced developments in this window.</p>}
            </div>
          ))}
        </div>
      </section>

      <section id="b-domains" className="bsec">
        <h2><span>3</span>Air, land, sea, space and cyber &amp; AI</h2>
        <div className="bgrid">
          {DOMAIN.map(([k, l]) => { const I = DOMAIN_ICON[k]; return (
            <div key={k} className={`bcard dom-${k}`}><h3><I size={18} /> {l}</h3>
              {(S.domains[k] ?? []).length ? (S.domains[k] ?? []).map((d, i) => <DevItem key={i} d={d} cites={cites} compact />) : <p className="bnone">No sourced developments in this window.</p>}
            </div>
          ); })}
        </div>
      </section>

      <section id="b-contracts" className="bsec">
        <h2><span>4</span>Defense industry: contracts &amp; procurement</h2>
        <div className="bdevs">{S.contracts.length ? S.contracts.map((d, i) => <DevItem key={i} d={d} cites={cites} />) : <p className="bnone">No contract or procurement reporting in this window.</p>}</div>
        {S.industry.length > 0 && <><h3 className="bsub"><Landmark size={15} /> Industry &amp; budgets</h3><div className="bdevs">{S.industry.map((d, i) => <DevItem key={i} d={d} cites={cites} />)}</div></>}
      </section>

      <section id="b-analysis" className="bsec">
        <h2><span>5</span>Strategic implications &amp; emerging trends</h2>
        <p className="bintro analysis">This section is <b>analysis</b>. It interprets the developments above and does not report new facts. Each statement is limited to facts in the cited reports and was checked automatically before publication.</p>
        <h3 className="bsub">Strategic implications</h3>
        {S.implications.length ? S.implications.map((p, i) => <div key={i} className="bana"><Badge kind="analysis" /><p>{p.text} <Cites ns={p.cites} cites={cites} /></p></div>) : <p className="bnone">No validated implications were produced for this window.</p>}
        <h3 className="bsub">Emerging trends</h3>
        {S.trends.length ? S.trends.map((p, i) => <div key={i} className="bana"><Badge kind="analysis" /><p>{p.text} <Cites ns={p.cites} cites={cites} /></p></div>) : <p className="bnone">No validated cross-cutting trends for this window.</p>}
        <h3 className="bsub">Emerging procurement signals</h3>
        {S.signals.length ? S.signals.map((p, i) => <div key={i} className="bana inferred"><Badge kind="inferred" /><p>{p.text} <Cites ns={p.cites} cites={cites} /></p></div>) : <p className="bnone">No inferred signals passed validation.</p>}
      </section>

      <section id="b-sources" className="bsec">
        <h2>Sources</h2>
        <ol className="bsources">
          {b.citations.map((c) => (
            <li key={c.n} value={c.n}><a href={c.url} target="_blank" rel="noopener noreferrer">{c.title} <ExternalLink size={11} className="inline opacity-60" /></a> — {c.source}, {new Date(c.published_at).toLocaleDateString()}</li>
          ))}
        </ol>
        <p className="bfoot">Generated {new Date(b.generated_at).toLocaleString()} · {b.generator} · {syn.synthesized ?? 0} developments synthesized, {syn.extractive ?? 0} given in the publishers' own words.</p>
      </section>
    </div>
  );
}
