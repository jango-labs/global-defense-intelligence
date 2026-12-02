import { useEffect, useState } from 'react';
import { AlertTriangle, Printer, History, FileWarning } from 'lucide-react';
import { ApiError, timeAgo, type Article } from '../lib/api';
import { EmptyNote } from './Panels';
import { BriefingV2, type BriefingV2Data } from './BriefingV2';

export interface Cite { n: number; article_id: number; title: string; url: string; source: string; published_at: string }
export interface Point { text: string; cites: number[]; basis?: 'confirmed' | 'inferred' }
export interface Briefing {
  id: number; briefing_date: string; generated_at: string; window_start: string; window_end: string;
  status: 'ok' | 'partial' | 'failed'; stale: boolean; stale_reason: string | null; generator: string; article_count: number;
  sections: {
    executive_overview: Point[];
    regions: Record<string, Point[]>;
    domains: Record<string, Point[]>;
    industry: Record<string, Point[]>;
    implications: Point[];
    procurement_signals: Point[];
  };
  citations: Cite[];
}
interface BriefingListItem { briefing_date: string; generated_at: string; status: string; article_count: number }

const REGION_LABEL: Record<string, string> = { NORTH_AMERICA: 'North America', EUROPE_NATO: 'Europe & NATO', ASIA_PACIFIC: 'Asia-Pacific', MIDDLE_EAST: 'Middle East', AFRICA: 'Africa', LATIN_AMERICA: 'Latin America' };
const DOMAIN_LABEL: Record<string, string> = { air: 'Air', land: 'Land', sea: 'Sea', space: 'Space', cyber_ai: 'Cyber & AI' };
const INDUSTRY_LABEL: Record<string, string> = { contract_awards: 'Contract awards', acquisitions: 'Major acquisitions', programs: 'New defense programs', budgets: 'Defense budgets', partnerships: 'Industry partnerships', mergers: 'Mergers & acquisitions', technologies: 'Emerging technologies' };

async function getJson<T>(url: string): Promise<T> {
  let r: Response;
  try { r = await fetch(url); } catch { throw new ApiError(0, 'The intelligence service is not reachable.'); }
  if (!r.ok) { let m = `Request failed (${r.status})`; try { const b = await r.json(); if (typeof b.detail === 'string') m = b.detail; } catch { /* */ } throw new ApiError(r.status, m); }
  return r.json();
}

export function BriefingView(_p: { onPickArticle: (a: Article) => void }) {
  const [list, setList] = useState<BriefingListItem[]>([]);
  const [date, setDate] = useState<string | null>(null);
  const [b, setB] = useState<Briefing | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => { getJson<BriefingListItem[]>('/api/briefings?limit=60').then(setList).catch(() => setList([])); }, []);
  useEffect(() => {
    setLoading(true); setErr(null);
    getJson<Briefing>(date ? `/api/briefings/${date}` : '/api/briefings/latest').then((x) => { setB(x); setLoading(false); }).catch((e) => { setErr((e as ApiError).message); setB(null); setLoading(false); });
  }, [date]);

  const Points = ({ pts }: { pts: Point[] }) => pts.length ? (
    <ul className="m-0 pl-5 flex flex-col gap-2">
      {pts.map((pt, i) => (
        <li key={i} className="text-[14.5px] leading-relaxed text-[#d5ddf5]">
          {pt.basis && <span className={`chip mr-2 ${pt.basis === 'confirmed' ? 'official' : ''}`}>{pt.basis === 'confirmed' ? 'Confirmed' : 'Inferred signal'}</span>}
          {pt.text}{' '}
          {pt.cites.map((n) => { const c = b!.citations.find((x) => x.n === n); return c ? <a key={n} href={c.url} target="_blank" rel="noopener noreferrer" title={`${c.source}: ${c.title}`} className="text-[11px] align-super text-[#9fb6ff] no-underline hover:underline mr-0.5">[{n}]</a> : null; })}
        </li>
      ))}
    </ul>
  ) : <p className="text-[13px] text-[color:var(--faint)] m-0">No sourced developments in this reporting window.</p>;

  return (
    <div className="p-5 sm:p-7" id="briefing">
      <div className="flex flex-wrap items-center gap-3 mb-4">
        <label className="flex items-center gap-2 text-[13px] text-[color:var(--muted)]"><History size={16} />
          <select className="ctl" value={date ?? ''} onChange={(e) => setDate(e.target.value || null)} aria-label="Briefing date">
            <option value="">Latest</option>
            {list.map((x) => <option key={x.briefing_date} value={x.briefing_date}>{x.briefing_date}{x.status !== 'ok' ? ` (${x.status})` : ''}</option>)}
          </select>
        </label>
        <div className="flex-1" />
        {b && <a className="nav-btn no-underline" href={`/api/briefings/${b.briefing_date}/print`} target="_blank" rel="noopener noreferrer"><Printer size={17} /> Print / PDF</a>}
      </div>
      {loading && <div className="flex flex-col gap-3">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-16" />)}</div>}
      {err && !loading && <EmptyNote icon={<FileWarning size={18} />} title="No briefing available" body={err} />}
      {b && !loading && (b.sections as unknown as { version?: number }).version === 2 && (<>
        {b.stale && <div className="flex gap-3 items-start p-3 mb-4 rounded-lg border border-[rgba(245,196,81,0.5)] bg-[rgba(80,60,10,0.25)] text-[13.5px]"><AlertTriangle size={18} className="text-[color:var(--gold)] flex-none mt-0.5" /><div><b>Stale briefing.</b> This is the briefing of {b.briefing_date}. {b.stale_reason ?? 'Today’s generation has not completed.'}</div></div>}
        <BriefingV2 b={b as unknown as BriefingV2Data} />
      </>)}
      {b && !loading && (b.sections as unknown as { version?: number }).version !== 2 && (<>
        {b.stale && <div className="flex gap-3 items-start p-3 mb-4 rounded-lg border border-[rgba(245,196,81,0.5)] bg-[rgba(80,60,10,0.25)] text-[13.5px]"><AlertTriangle size={18} className="text-[color:var(--gold)] flex-none mt-0.5" /><div><b>Stale briefing.</b> This is the briefing of {b.briefing_date}. {b.stale_reason ?? 'Today’s generation has not completed.'}</div></div>}
        <div className="text-[12.5px] text-[color:var(--muted)] mb-5">
          Briefing date <b className="text-white">{b.briefing_date}</b> · reporting window {new Date(b.window_start).toLocaleString()} – {new Date(b.window_end).toLocaleString()} · {b.article_count} source articles · generated {timeAgo(b.generated_at)} by {b.generator}
        </div>
        <Section title="Executive Overview"><Points pts={b.sections.executive_overview} /></Section>
        <Section title="Regional Intelligence">{Object.entries(REGION_LABEL).map(([k, l]) => <Sub key={k} title={l}><Points pts={b.sections.regions[k] ?? []} /></Sub>)}</Section>
        <Section title="Defense Domain Intelligence">{Object.entries(DOMAIN_LABEL).map(([k, l]) => <Sub key={k} title={l}><Points pts={b.sections.domains[k] ?? []} /></Sub>)}</Section>
        <Section title="Defense Industry Developments">{Object.entries(INDUSTRY_LABEL).map(([k, l]) => <Sub key={k} title={l}><Points pts={b.sections.industry[k] ?? []} /></Sub>)}</Section>
        <Section title="Strategic Implications"><Points pts={b.sections.implications} /></Section>
        <Section title="Emerging Procurement Signals"><p className="text-[12.5px] text-[color:var(--muted)] mt-0">Confirmed items are stated in the cited reporting. Inferred signals are possibilities suggested by the reporting, not announced procurements.</p><Points pts={b.sections.procurement_signals} /></Section>
        <Section title="Sources">
          <ol className="m-0 pl-6 text-[12.5px] text-[color:var(--muted)] flex flex-col gap-1">
            {b.citations.map((c) => <li key={c.n} value={c.n}><a href={c.url} target="_blank" rel="noopener noreferrer" className="text-[#b7c6f0]">{c.title}</a> — {c.source}, {new Date(c.published_at).toLocaleDateString()}</li>)}
          </ol>
        </Section>
      </>)}
    </div>
  );
}
const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="mb-7"><h3 className="display text-[22px] font-bold tracking-wide m-0 mb-3 pb-2 border-b border-[color:var(--line)]">{title}</h3>{children}</section>
);
const Sub = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <div className="mb-4"><h4 className="text-[13px] uppercase tracking-wider text-[#9fb6ff] m-0 mb-2">{title}</h4>{children}</div>
);
