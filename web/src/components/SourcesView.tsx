import { useEffect, useState } from 'react';
import { ServerCrash, ExternalLink } from 'lucide-react';
import { api, marketApi, timeAgo, type SourceInfo, type Coverage, ApiError } from '../lib/api';
import { EmptyNote } from './Panels';

const HEALTH: Record<string, string> = { ok: '#34d399', degraded: '#f5c451', failing: '#f87171', disabled: '#64748b', unknown: '#64748b' };

export function SourcesView() {
  const [rows, setRows] = useState<SourceInfo[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [cov, setCov] = useState<Coverage | null>(null);
  useEffect(() => { marketApi.coverage().then(setCov).catch(() => undefined); }, []);
  useEffect(() => { api.sources().then(setRows).catch((e) => setErr((e as ApiError).message)); }, []);
  return (
    <div className="p-5">
      <p className="text-[13px] text-[color:var(--muted)] mt-0">Only official RSS/Atom feeds and other explicitly permitted channels are collected. Restricted publications are linked, never scraped. Official government sources are labelled separately from journalism.</p>
      {cov && (
        <div className="cov-summary" data-testid="coverage-summary">
          <b>{cov.countries_with_adopted_source}</b> of {cov.countries_total} countries have an adopted official feed or procurement source; <b>{cov.countries_with_fresh_source}</b> with a fresh item (last 14 days). Uncovered countries are a coverage gap, not a lack of activity.
          <div className="kmeta">{Object.entries(cov.by_state).map(([k, v]) => `${v} ${k}`).join(' · ')} · U.S. sources are {Math.round(cov.us_share_of_automated_sources * 100)}% of automated sources · {cov.languages ? `${Object.keys(cov.languages).length} languages` : ''}{cov.us_share_of_items_30d != null ? ` · U.S. sources are ${Math.round(cov.us_share_of_items_30d * 100)}% of items (30 days)` : ''} · by region: {cov.by_region.map((r) => `${r.region.replace(/_/g, ' ').toLowerCase()} ${r.countries}`).join(', ')}</div>
        </div>
      )}
      {err && <EmptyNote icon={<ServerCrash size={18} />} title="Source status unavailable" body={err} />}
      {rows === null && !err && <div className="skeleton h-40" />}
      {rows && (
        <table className="w-full text-[13px] border-collapse">
          <thead><tr className="text-left text-[color:var(--muted)] text-[11.5px] uppercase tracking-wider"><th className="py-2">Source</th><th>Type</th><th>Access</th><th>Health</th><th className="text-right">7 days</th></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className="border-t border-[rgba(120,150,255,0.1)] align-top">
                <td className="py-2 pr-2"><a href={s.homepage} target="_blank" rel="noopener noreferrer" className="no-underline hover:underline font-medium">{s.name} <ExternalLink size={11} className="inline opacity-50" /></a>
                  {s.last_error && s.health !== 'ok' && <div className="text-[11.5px] text-[#f8a5a5] mt-0.5 break-words">{s.last_error}</div>}</td>
                <td className="pr-2 capitalize">{s.kind}</td>
                <td className="pr-2 text-[12px] text-[color:var(--muted)]">{s.access}</td>
                <td className="pr-2 whitespace-nowrap"><span className="inline-block w-2 h-2 rounded-full mr-1.5" style={{ background: HEALTH[s.health] ?? '#64748b' }} />{s.enabled ? s.health : 'disabled'}<div className="text-[11px] text-[color:var(--faint)]">{s.last_success_at ? `ok ${timeAgo(s.last_success_at)}` : 'never succeeded'}</div></td>
                <td className="text-right">{s.articles_7d}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
