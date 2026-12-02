import { Fragment, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { AlertTriangle, ArrowUp, BookOpen, ExternalLink, FileDown, FileText, Globe2, Landmark, Link2, MessageSquarePlus, ScrollText, Sparkles, X, BarChart3 } from 'lucide-react';
import { askApi, flagEmoji, ApiError, type AskPoint, type AskResult, type AskScope, type AskSource } from '../lib/api';
import type { NavHandlers } from './EntityProfile';

// Ask GDI: an evidence-grounded analyst. Every statement shown here came back from the server already validated against the
// cited stored records; this component only renders it, numbers the citations and wires navigation into the rest of the app.

type Turn = { id: number; question: string; result?: AskResult; error?: string; status?: number };
const STORE = 'gdi.ask.turns.v1';
const STEPS = ['Understanding the question', 'Searching stored reporting and official records', 'Drafting the answer from the evidence', 'Checking every statement against its sources'];
const BASIS: Record<string, string> = { confirmed: 'Confirmed', reported: 'Reported', anticipated: 'Anticipated', analysis: 'Analysis' };
const BASIS_HELP: Record<string, string> = {
  confirmed: 'Stated by an official source or an official award record',
  reported: 'Stated in news reporting; not officially confirmed',
  anticipated: 'Expected or planned; not yet announced or awarded',
  analysis: 'Interpretation of the cited sources, not reported fact',
};
const OUTCOME: Record<string, string> = {
  answered_extractive: 'Language model unavailable: showing the strongest evidence verbatim',
  insufficient: 'Insufficient evidence',
};

const load = (): Turn[] => { try { return JSON.parse(sessionStorage.getItem(STORE) || '[]') as Turn[]; } catch { return []; } };
const save = (t: Turn[]) => { try { sessionStorage.setItem(STORE, JSON.stringify(t.filter((x) => x.result).slice(-12))); } catch { /* storage unavailable */ } };
const dateOf = (s: AskSource) => (s.published_at || s.date || '').slice(0, 10);
const ctxOf = (r?: AskResult): Partial<AskScope> | null => r ? {
  countries: r.scope.countries, regions: r.scope.regions, domains: r.scope.domains, entities: r.scope.entities, entity_names: r.scope.entity_names,
  since: r.scope.since, until: r.scope.until, period_label: r.scope.period_label, keywords: r.scope.keywords,
} : null;

export function AskPanel(p: { onClose: () => void; nav: NavHandlers; onShowGlobe: (label: string, counts: { iso2: string; n: number }[]) => void; compact: boolean; reducedMotion: boolean }) {
  const [turns, setTurns] = useState<Turn[]>(load);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [sugg, setSugg] = useState<string[] | null>(null);
  const ac = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { const c = new AbortController(); askApi.suggestions(c.signal).then((r) => setSugg(r.suggestions)).catch(() => setSugg([])); return () => c.abort(); }, []);
  useEffect(() => { save(turns); }, [turns]);
  useEffect(() => () => ac.current?.abort(), []);
  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => { const s = (Date.now() - t0) / 1000; setElapsed(Math.floor(s)); setStep(s < 1.2 ? 0 : s < 3 ? 1 : s < 25 ? 2 : 3); }, 400);
    return () => clearInterval(id);
  }, [busy]);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: p.reducedMotion ? 'auto' : 'smooth' }); }, [turns.length, busy, p.reducedMotion]);

  const submit = async (question: string) => {
    const text = question.trim();
    if (busy || text.length < 3) return;
    const prev = [...turns].reverse().find((t) => t.result)?.result;
    const id = Date.now();
    setTurns((t) => [...t, { id, question: text }]);
    setQ(''); setBusy(true); setStep(0); setElapsed(0);
    ac.current = new AbortController();
    try {
      const r = await askApi.ask(text, ctxOf(prev), ac.current.signal);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, result: r } : x)));
    } catch (e) {
      const err = e as ApiError;
      if (err.name === 'AbortError') setTurns((t) => t.filter((x) => x.id !== id));
      else setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: err.message, status: err.status } : x)));
    }
    setBusy(false);
    setTimeout(() => input.current?.focus(), 50);
  };

  const reset = () => { ac.current?.abort(); setTurns([]); setBusy(false); };

  return (
    <motion.aside className="ask-panel glass" aria-label="Ask GDI" initial={{ x: p.compact ? 0 : -30, y: p.compact ? 30 : 0, opacity: 0 }} animate={{ x: 0, y: 0, opacity: 1 }}
      exit={{ x: p.compact ? 0 : -30, y: p.compact ? 30 : 0, opacity: 0 }} transition={{ type: 'spring', stiffness: 260, damping: 30 }}>
      <div className="ask-head">
        <span className="ask-mark" aria-hidden><Sparkles size={18} /></span>
        <div className="min-w-0 flex-1">
          <h2 className="glass-title m-0">Ask GDI</h2>
          <div className="ask-sub">Analyst answers drawn only from stored reporting and official records</div>
        </div>
        {turns.length > 0 && <button className="nav-btn" style={{ height: 34 }} onClick={reset} title="Start a new conversation" aria-label="New conversation"><MessageSquarePlus size={18} /></button>}
        <button className="nav-btn" style={{ height: 34 }} onClick={p.onClose} aria-label="Close Ask GDI"><X size={20} /></button>
      </div>

      <div className="ask-scroll scroll-y panel-scroll" ref={scroller}>
        {turns.length === 0 && (
          <div className="ask-intro">
            <p>Ask about countries, contractors, programs, technologies, contracts or trends. GDI searches its stored articles, official award records and
              knowledge graph, then answers with numbered citations. Every statement is checked against its sources before it is shown; if the evidence
              is not there, GDI says so.</p>
            <div className="ask-legend">{(['confirmed', 'reported', 'anticipated', 'analysis'] as const).map((b) => <span key={b} title={BASIS_HELP[b]}><span className={`kgs ${b === 'analysis' ? 'ask-analysis' : b}`}>{BASIS[b]}</span> {BASIS_HELP[b]}</span>)}</div>
            <div className="ask-label">Suggested research questions</div>
            {sugg === null && [0, 1, 2].map((i) => <div key={i} className="skeleton h-9 my-1.5" />)}
            <div className="flex flex-col gap-1.5">{sugg?.map((s) => <button key={s} className="ask-sugg" onClick={() => submit(s)}>{s}</button>)}</div>
          </div>
        )}
        {turns.map((t, i) => (
          <div key={t.id} className="ask-turn">
            <div className="ask-q"><span>{t.question}</span></div>
            {t.result && <Answer r={t.result} nav={p.nav} onShowGlobe={p.onShowGlobe} onFollow={submit} latest={i === turns.length - 1} busy={busy} />}
            {t.error && (
              <div className="ask-error" role="alert">
                <AlertTriangle size={17} />
                <div className="flex-1"><b>{t.status === 429 ? 'Too many questions' : t.status === 422 ? 'Question not accepted' : t.status === 503 ? 'Analyst busy' : 'Could not answer'}</b>
                  <div>{t.error}</div></div>
                {t.status !== 422 && i === turns.length - 1 && <button className="nav-btn" style={{ height: 30 }} onClick={() => { setTurns((x) => x.filter((y) => y.id !== t.id)); submit(t.question); }}>Retry</button>}
              </div>
            )}
          </div>
        ))}
        {busy && (
          <div className="ask-loading" role="status" aria-live="polite">
            {STEPS.map((s, i) => <div key={s} className={i < step ? 'done' : i === step ? 'now' : ''}><span className="dot" />{s}</div>)}
            <div className="flex items-center gap-3 mt-2"><span className="kmeta">{elapsed}s · local model answers typically take 20–60 s</span><div className="flex-1" />
              <button className="nav-btn" style={{ height: 28 }} onClick={() => ac.current?.abort()}>Cancel</button></div>
          </div>
        )}
      </div>

      <form className="ask-input" onSubmit={(e) => { e.preventDefault(); submit(q); }}>
        <textarea ref={input} value={q} onChange={(e) => setQ(e.target.value.slice(0, 500))} rows={2} disabled={busy} aria-label="Ask a question"
          placeholder={turns.some((t) => t.result) ? 'Ask a follow-up, e.g. “and over the last 30 days?”' : 'e.g. Which contracts were awarded for hypersonic weapons since September?'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(q); } }} />
        <button className="ask-send" type="submit" disabled={busy || q.trim().length < 3} aria-label="Send question"><ArrowUp size={20} /></button>
        <div className="ask-count">{q.length > 400 ? `${q.length}/500` : ''}</div>
      </form>
    </motion.aside>
  );
}

function Answer({ r, nav, onShowGlobe, onFollow, latest, busy }: { r: AskResult; nav: NavHandlers; onShowGlobe: (label: string, c: { iso2: string; n: number }[]) => void;
  onFollow: (q: string) => void; latest: boolean; busy: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const num = new Map(r.sources.map((s, i) => [s.id, i + 1]));
  const a = r.answer;
  const cite = (ids: string[]) => ids.filter((c) => num.has(c)).map((c) => (
    <button key={c} className={`ask-cite ${open === c ? 'on' : ''}`} onClick={() => setOpen(open === c ? null : c)} aria-label={`Source ${num.get(c)}`} title="Show source">{num.get(c)}</button>));
  const point = (x: AskPoint, k: number) => (
    <li key={k}><span className={`kgs ${x.basis === 'analysis' ? 'ask-analysis' : x.basis}`} title={BASIS_HELP[x.basis]}>{BASIS[x.basis]}</span> <span>{x.text}</span> {cite(x.citations)}</li>);
  const opened = r.sources.find((s) => s.id === open);
  const globeCounts = () => {
    const m = new Map<string, number>();
    for (const s of r.sources) for (const iso of [...(s.countries ?? []), ...(s.customer_iso2 ? [s.customer_iso2] : [])]) m.set(iso, (m.get(iso) ?? 0) + 1);
    for (const iso of r.navigation.countries) if (!m.has(iso)) m.set(iso, 1);
    return [...m].map(([iso2, n]) => ({ iso2, n }));
  };
  const ev = r.meta.evidence_counts;
  return (
    <div className="ask-answer">
      <div className="ask-meta">
        <span>{r.period_label}</span><span>·</span><span>{r.sources.length} cited source{r.sources.length === 1 ? '' : 's'}</span><span>·</span>
        <span title={`${ev.articles ?? 0} articles, ${ev.contracts ?? 0} contracts, ${ev.relationships ?? 0} relationships retrieved`}>{(ev.articles ?? 0) + (ev.contracts ?? 0) + (ev.relationships ?? 0)} retrieved</span>
        <span>·</span><span>{r.meta.cached ? 'reused' : `${(r.meta.ms / 1000).toFixed(0)} s`}</span>
        {r.meta.cached && <span className="chip" title="Asked recently with no new data stored since: the validated answer was reused">cached</span>}
        {r.scope.inherited.length > 0 && <span className="chip" title="Carried over from the previous question">context: {r.scope.inherited.join(', ')}</span>}
      </div>
      {OUTCOME[r.meta.outcome] && <div className={`ask-note ${r.meta.outcome}`}><AlertTriangle size={14} /> {OUTCOME[r.meta.outcome]}</div>}
      {a.summary && <p className="ask-summary">{a.summary} {cite(a.summary_citations)}</p>}
      {opened && <SourceCard s={opened} n={num.get(opened.id)!} nav={nav} onClose={() => setOpen(null)} />}
      {a.findings.length > 0 && <><div className="ask-label">Findings</div><ul className="ask-list">{a.findings.map(point)}</ul></>}
      {a.analysis.length > 0 && <><div className="ask-label">Analysis <span className="kmeta">interpretation, not reported fact</span></div><ul className="ask-list analysis">{a.analysis.map(point)}</ul></>}
      {a.gaps.length > 0 && <><div className="ask-label">Evidence gaps</div><ul className="ask-gaps">{a.gaps.map((g) => <li key={g}>{g}</li>)}</ul></>}

      {(r.navigation.countries.length > 0 || r.navigation.entities.length > 0) && (
        <div className="ask-nav">
          <div className="kchips">
            {r.navigation.countries.slice(0, 6).map((iso) => <button key={iso} className="kchip country sm" onClick={() => nav.openCountry(iso)} title="Open country panel">{flagEmoji(iso)} {iso}</button>)}
            {r.navigation.entities.slice(0, 7).map((e) => <button key={e.id} className="kchip sm" onClick={() => nav.openEntity(e.id)} title="Open intelligence profile">{e.name}</button>)}
          </div>
        </div>
      )}
      <div className="ask-actions">
        {r.navigation.countries.length > 0 && <button className="nav-btn" onClick={() => onShowGlobe(r.question, globeCounts())}><Globe2 size={16} /> Show on globe</button>}
        {r.run_id && <a className="nav-btn no-underline" href={askApi.reportUrl(r.run_id)} target="_blank" rel="noopener noreferrer"><FileDown size={16} /> Export report</a>}
        {r.sources.length > 0 && <button className="nav-btn" onClick={() => setShowAll((v) => !v)}><BookOpen size={16} /> {showAll ? 'Hide' : 'All'} sources</button>}
      </div>
      {showAll && <ol className="ask-sources">{r.sources.map((s) => <li key={s.id}><SourceLine s={s} n={num.get(s.id)!} onOpen={() => setOpen(s.id)} /></li>)}</ol>}
      {latest && a.follow_ups.length > 0 && (
        <div className="ask-follow"><div className="ask-label">Follow-up questions</div>
          {a.follow_ups.map((f) => <button key={f} className="ask-sugg" disabled={busy} onClick={() => onFollow(f)}>{f}</button>)}</div>
      )}
    </div>
  );
}

const TYPE_ICON = { article: FileText, contract: Landmark, relationship: Link2, statistic: BarChart3 } as const;

function SourceLine({ s, n, onOpen }: { s: AskSource; n: number; onOpen: () => void }) {
  const Icon = TYPE_ICON[s.type] ?? ScrollText;
  return (
    <button className="ask-srcline" onClick={onOpen}>
      <span className="ask-cite on">{n}</span><Icon size={14} className="flex-none opacity-70" />
      <span className="min-w-0 flex-1 clamp2">{s.title || label(s)}</span>
      <span className="kmeta whitespace-nowrap">{s.source ? s.source.replace(/ \(official award record\)$/, '') : 'GDI'}{dateOf(s) ? ` · ${dateOf(s)}` : ''}</span>
    </button>
  );
}

// official award descriptions are upper case: sentence-case them but keep designators such as F-35 or AN/TPY-2
const sentence = (t: string) => { const l = t.toLowerCase().replace(/\b[a-z]*[\d/][\w/-]*\b/g, (m) => m.toUpperCase()); return l.charAt(0).toUpperCase() + l.slice(1); };
const label = (s: AskSource) =>
  s.type === 'contract' ? `${s.contractor ?? 'Contractor'} — ${s.customer ?? 'customer'}${s.item ? ` (${s.item})` : ''}${s.value_text ? `, ${s.value_text}` : ''}`
    : s.type === 'relationship' ? `${s.subject} ${s.predicate?.replace(/_/g, ' ')} ${s.object}` : s.text ?? s.metric ?? s.id;

function SourceCard({ s, n, nav, onClose }: { s: AskSource; n: number; nav: NavHandlers; onClose: () => void }) {
  const ent = (id?: number, name?: string) => id && name ? <button className="kchip sm" onClick={() => nav.openEntity(id)}>{name}</button> : null;
  return (
    <div className="ask-card" role="region" aria-label={`Source ${n}`}>
      <div className="flex items-start gap-2">
        <span className="ask-cite on">{n}</span>
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-[13.5px] leading-snug">{s.title || label(s)}</div>
          <div className="kmeta mt-0.5 flex flex-wrap gap-x-2 items-center">
            <span>{s.source ?? `GDI ${s.type}`}</span>{dateOf(s) && <span>· {dateOf(s)}</span>}
            {s.official && <span className="chip official">Official</span>}
            {s.status && <span className={`kgs ${s.status}`}>{s.status}</span>}
            {s.summary_kind === 'feed' && <span title="Text from the publisher's own feed">publisher excerpt</span>}
            {s.summary_kind === 'ai' && <span title="Machine summary of the publisher's feed text">AI summary of feed text</span>}
          </div>
        </div>
        <button className="nav-btn" style={{ height: 26, padding: '0 6px' }} onClick={onClose} aria-label="Close source"><X size={15} /></button>
      </div>
      {(s.summary || (s.type === 'contract' && s.text)) && <p className="text-[12.5px] text-[#c9d3ef] my-2 leading-relaxed">{s.type === 'contract' ? sentence(s.text!) : s.summary}</p>}
      {s.type === 'contract' && s.value_text && <div className="text-[12.5px] mb-1">Award value: <b>{s.value_text}</b></div>}
      <div className="kchips mt-1">
        {ent(s.contractor_id, s.contractor)}{ent(s.customer_id, s.customer)}{ent(s.item_id, s.item)}
        {s.countries?.slice(0, 4).map((iso) => <Fragment key={iso}><button className="kchip country sm" onClick={() => nav.openCountry(iso)}>{flagEmoji(iso)} {iso}</button></Fragment>)}
        {s.url?.startsWith('http') && <a className="kchip sm no-underline" href={s.url} target="_blank" rel="noopener noreferrer">Open original <ExternalLink size={11} /></a>}
      </div>
    </div>
  );
}
