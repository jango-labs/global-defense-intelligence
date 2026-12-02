import { useEffect, useState } from 'react';
import { ExternalLink, Landmark } from 'lucide-react';
import { marketApi, timeAgo, type MarketCountry, type MarketEvent } from '../lib/api';
import { STATUS_HELP, STATUS_LABEL } from './WatchPanel';

// Official procurement records and published budget statistics for one buyer country. Original amount and currency always come first;
// a conversion appears only when an ECB rate exists and is labelled indicative. Coverage gaps are stated, not hidden.

const STAGE: Record<string, string> = { budget: 'Budget', requirement: 'Planned requirement', tender: 'Tender', award: 'Award', contract: 'Contract award', delivery: 'Delivery', export: 'Export', investment: 'Investment', partnership: 'Partnership', other: 'Notice' };
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
const fmt = (v: number) => v >= 1e9 ? `${(v / 1e9).toFixed(2)} bn` : v >= 1e6 ? `${(v / 1e6).toFixed(1)} m` : v.toLocaleString(undefined, { maximumFractionDigits: 0 });

function amountText(e: MarketEvent) {
  if (e.amount == null) return e.amount_text ? <span>{e.amount_text} <i className="kmeta">(currency not specified)</i></span> : null;
  if (!e.currency || e.currency_ambiguous) return <span>{e.amount_text ?? e.amount.toLocaleString()} <i className="kmeta">(currency not specified)</i></span>;
  return <span>{fmt(e.amount)} {e.currency}{e.indicative && <i className="kmeta" title={`ECB reference rate of ${e.indicative.rate_date}; indicative only`}> ≈ {fmt(e.indicative.amount)} {e.indicative.currency} indicative</i>}</span>;
}

function Spark({ points, unit }: { points: { year: number; value: number }[]; unit: string }) {
  if (points.length < 2) return null;
  const W = 220, H = 44, xs = points.map((p) => p.year), ys = points.map((p) => p.value);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y1 = Math.max(...ys), y0 = Math.min(0, ...ys);
  const px = (x: number) => 4 + ((x - x0) / Math.max(1, x1 - x0)) * (W - 8), py = (y: number) => H - 4 - ((y - y0) / Math.max(1e-9, y1 - y0)) * (H - 10);
  return (
    <svg width={W} height={H} role="img" aria-label={`${unit}, ${x0} to ${x1}`} className="market-spark">
      <polyline fill="none" stroke="#7fa6ff" strokeWidth="1.6" points={points.map((p) => `${px(p.year)},${py(p.value)}`).join(' ')} />
      <circle cx={px(points[points.length - 1].year)} cy={py(points[points.length - 1].value)} r="3" fill="#f5c451" />
    </svg>
  );
}

export function MarketSection({ iso2, name }: { iso2: string; name: string }) {
  const [d, setD] = useState<MarketCountry | null>(null);
  const [ev, setEv] = useState<MarketEvent[] | null>(null);
  const [n, setN] = useState(6);
  const [status, setStatus] = useState<string>('');
  const [err, setErr] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    setD(null); setErr(false);
    marketApi.country(iso2, ac.signal).then(setD).catch((e) => { if (e.name !== 'AbortError') setErr(true); });
    return () => ac.abort();
  }, [iso2]);
  useEffect(() => {
    const ac = new AbortController();
    setEv(null);
    marketApi.events({ country: iso2, status: status || undefined, to: 'EUR', limit: n }, ac.signal).then((r) => setEv(r.events)).catch(() => undefined);
    return () => ac.abort();
  }, [iso2, n, status]);

  const bud = d?.budget.milex_constant_usd, share = d?.budget.milex_gdp_share;
  const last = bud?.points[bud.points.length - 1], lastShare = share?.points[share.points.length - 1];
  return (
    <details className="market-section">
      <summary><Landmark size={14} /> Procurement &amp; budget{d ? <span className="kmeta"> · {d.total ? `${d.total} official record${d.total === 1 ? '' : 's'}` : 'no records'}{last ? ` · ${last.year} spend ${fmt(last.value * 1e6)} US$` : ''}</span> : null}</summary>
      {err && <div className="kmeta">Procurement data is unavailable right now.</div>}
      {d && (
        <div className="market-body">
          {d.source_coverage.length > 0 && (
            <div className="market-cov" aria-label="Sources covering this country">
              {d.source_coverage.map((c) => <span key={c.key} className={`cov-chip ${c.state}`} title={`${c.name}: ${c.state}${c.newest_at ? ', newest item ' + timeAgo(c.newest_at) : ''}${c.language && c.language !== 'en' ? ' (' + c.language + ')' : ''}`}>{c.name} · {c.state}</span>)}
            </div>
          )}
          {d.total === 0 && <div className="market-gap">No adopted official procurement feed covers {name} as a buyer, so nothing is shown here. That is a coverage gap, not evidence that {name} buys nothing.</div>}
          {d.total > 0 && (
            <div className="market-chips" role="group" aria-label="Filter by evidence level">
              <button className={`kgs all ${status === '' ? 'on' : ''}`} onClick={() => setStatus('')}>All {d.total}</button>
              {Object.entries(d.by_status).map(([k, v]) => <button key={k} className={`kgs ${k} ${status === k ? 'on' : ''}`} title={STATUS_HELP[k as keyof typeof STATUS_HELP]} onClick={() => setStatus(status === k ? '' : k)}>{STATUS_LABEL[k as keyof typeof STATUS_LABEL] ?? k} {v}</button>)}
            </div>
          )}
          {bud && (
            <div className="market-budget">
              <div className="kmeta">Military expenditure ({bud.unit}, {bud.basis})</div>
              <Spark points={bud.points} unit={bud.unit} />
              {last && <div className="market-fig">{last.year}: <b>{fmt(last.value * 1e6)} US$</b>{lastShare ? <> · {lastShare.value.toFixed(2)}% of GDP</> : null}</div>}
              {d.budget_attribution && <div className="kmeta">{d.budget_attribution} · non-commercial use</div>}
            </div>
          )}
          {ev && ev.length > 0 && (
            <ul className="market-list">
              {ev.map((e) => (
                <li key={e.id}>
                  <div className="market-row-top"><span className={`kgs ${e.status}`} title={STATUS_HELP[e.status]}>{STATUS_LABEL[e.status]}</span><span className="kmeta">{STAGE[e.stage] ?? e.stage} · {day(e.announced_at)}</span></div>
                  <div className="market-title" lang={e.language ?? undefined}>{e.title}</div>
                  {e.title_en && e.title_en !== e.title && <div className="market-en"><span className="kmeta">English title (published by the source)</span> {e.title_en}</div>}
                  <div className="market-meta">
                    {e.supplier && <span>{e.supplier}</span>}
                    {amountText(e)}
                    {e.deadline_at && <span>deadline {day(e.deadline_at)}</span>}
                    {e.url && <a href={e.url} target="_blank" rel="noopener noreferrer" aria-label="Open the original notice"><ExternalLink size={12} /> notice</a>}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {d.total > n && <button className="nav-btn" style={{ height: 28, fontSize: 12.5 }} onClick={() => setN(n + 6)}>Show more</button>}
          {d.sources.length > 0 && <div className="kmeta market-attr">Sources: {d.sources.map((s) => s.attribution ?? s.name).join(' · ')}</div>}
        </div>
      )}
    </details>
  );
}
