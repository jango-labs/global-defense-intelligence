// Knowledge-graph explorer: neighbourhood of an entity or country. Solid edges = typed, evidence-backed relationships
// (coloured by status); dashed = co-mentions (same articles, not relationships). Layout: small force simulation run once.
import { useEffect, useMemo, useState } from 'react';
import { Search, Globe2, User, ExternalLink, X } from 'lucide-react';
import { ApiError, flagEmoji, intel, type EntitySummary, type GraphData, type GraphEdge, type GraphNode, type RelationshipDetail } from '../lib/api';
import { StatusBadge, VERIF_HELP, type NavHandlers } from './EntityProfile';
import { EmptyNote } from './Panels';

const W = 900, H = 560;
const KIND_COLOR: Record<string, string> = { country: '#f5c451', contractor: '#6ea0ff', agency: '#34d399', service: '#2dd4bf', program: '#b69bff', platform: '#3ee8ff',
  technology: '#94a3b8', contract_vehicle: '#94a3b8' };
const STATUS_COLOR: Record<string, string> = { confirmed: '#f5c451', reported: '#6ea0ff', anticipated: '#f59e5b', reference: '#94a3b8' };

function layout(nodes: GraphNode[], edges: GraphEdge[], center: string | null) {
  const pos = new Map<string, { x: number; y: number; vx: number; vy: number }>();
  nodes.forEach((n, i) => {
    const a = (i / Math.max(1, nodes.length)) * Math.PI * 2;
    pos.set(n.id, n.id === center ? { x: W / 2, y: H / 2, vx: 0, vy: 0 } : { x: W / 2 + Math.cos(a) * 220, y: H / 2 + Math.sin(a) * 180, vx: 0, vy: 0 });
  });
  for (let it = 0; it < 320; it++) {
    const alpha = 1 - it / 320;
    for (const a of nodes) for (const b of nodes) {
      if (a.id >= b.id) continue;
      const pa = pos.get(a.id)!, pb = pos.get(b.id)!;
      let dx = pa.x - pb.x, dy = pa.y - pb.y; const d2 = Math.max(80, dx * dx + dy * dy); const f = (5200 / d2) * alpha;
      const d = Math.sqrt(d2); dx /= d; dy /= d;
      pa.vx += dx * f; pa.vy += dy * f; pb.vx -= dx * f; pb.vy -= dy * f;
    }
    for (const e of edges) {
      const pa = pos.get(e.source), pb = pos.get(e.target); if (!pa || !pb) continue;
      const dx = pb.x - pa.x, dy = pb.y - pa.y, d = Math.max(1, Math.hypot(dx, dy));
      const rest = e.type === 'relationship' ? 150 : 210, k = (d - rest) * 0.012 * alpha;
      pa.vx += (dx / d) * k; pa.vy += (dy / d) * k; pb.vx -= (dx / d) * k; pb.vy -= (dy / d) * k;
    }
    for (const n of nodes) {
      const p = pos.get(n.id)!;
      if (n.id === center) { p.x = W / 2; p.y = H / 2; p.vx = p.vy = 0; continue; }
      p.vx += (W / 2 - p.x) * 0.002; p.vy += (H / 2 - p.y) * 0.002;
      p.x = Math.min(W - 60, Math.max(60, p.x + p.vx)); p.y = Math.min(H - 30, Math.max(30, p.y + p.vy));
      p.vx *= 0.6; p.vy *= 0.6;
    }
  }
  return pos;
}

export function GraphExplorer({ start, nav }: { start: { entity?: number; country?: string }; nav: NavHandlers }) {
  const [focus, setFocus] = useState(start);
  const [comentions, setComentions] = useState(true);
  const [minConf, setMinConf] = useState(0.6);
  const [g, setG] = useState<GraphData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<GraphNode | null>(null);
  const [edge, setEdge] = useState<RelationshipDetail | null>(null);
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<EntitySummary[]>([]);
  useEffect(() => {
    const ac = new AbortController();
    setErr(null); setEdge(null);
    intel.graph({ ...focus, comentions, min_confidence: minConf }, ac.signal).then((d) => { setG(d); setSel(d.nodes.find((n) => n.id === d.center) ?? null); })
      .catch((e) => { if (e.name !== 'AbortError') setErr((e as ApiError).message); });
    return () => ac.abort();
  }, [focus, comentions, minConf]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const ac = new AbortController();
    const t = setTimeout(() => intel.entities(q, undefined, 8, ac.signal).then(setHits).catch(() => {}), 200);
    return () => { clearTimeout(t); ac.abort(); };
  }, [q]);
  const pos = useMemo(() => (g ? layout(g.nodes, g.edges, g.center) : new Map()), [g]);
  const recenter = (n: GraphNode) => { setSel(n); setFocus(n.type === 'country' ? { country: n.iso2 } : { entity: n.entity_id }); };
  const typed = g?.edges.filter((e) => e.type === 'relationship').length ?? 0;

  return (
    <div className="kgx">
      <div className="kgx-bar">
        <div className="relative flex-1 min-w-[220px]">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[color:var(--muted)]" />
          <input className="ctl w-full" style={{ paddingLeft: 34 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a contractor, program, platform, agency…" aria-label="Find entity" />
          {hits.length > 0 && (
            <ul className="kgx-hits glass">{hits.map((h) => <li key={h.id}><button onClick={() => { setQ(''); setHits([]); setFocus({ entity: h.id }); }}><span className="kdot" style={{ background: KIND_COLOR[h.kind] }} />{h.name} <span className="kmeta">{h.kind} · {h.article_count}</span></button></li>)}</ul>
          )}
        </div>
        <label className="kgx-opt"><input type="checkbox" checked={comentions} onChange={(e) => setComentions(e.target.checked)} /> Show co-mentions</label>
        <label className="kgx-opt">Min. confidence <input type="range" min={0.4} max={0.95} step={0.05} value={minConf} onChange={(e) => setMinConf(Number(e.target.value))} /> {minConf.toFixed(2)}</label>
      </div>
      <div className="kgx-legend">
        {Object.entries({ country: 'Country', contractor: 'Contractor', agency: 'Agency', service: 'Military org.', program: 'Program', platform: 'Platform' }).map(([k, l]) => <span key={k}><span className="kdot" style={{ background: KIND_COLOR[k] }} />{l}</span>)}
        <span className="sep" />
        {(['confirmed', 'reported', 'anticipated'] as const).map((s) => <span key={s}><svg width="22" height="6"><line x1="0" y1="3" x2="22" y2="3" stroke={STATUS_COLOR[s]} strokeWidth="2.5" /></svg>{s}</span>)}
        <span><svg width="22" height="6"><line x1="0" y1="3" x2="22" y2="3" stroke="#7d8db8" strokeWidth="1.5" strokeDasharray="3 3" /></svg>co-mention (not a relationship)</span>
      </div>
      {err && <EmptyNote icon={<X size={18} />} title="Graph unavailable" body={err} />}
      {g && g.nodes.length <= 1 && <EmptyNote icon={<Search size={18} />} title="No connections yet" body="Nothing in the stored reporting links this node to others at the selected confidence. Try showing co-mentions or lowering the threshold." />}
      {g && g.nodes.length > 1 && (
        <div className="kgx-main">
          <svg viewBox={`0 0 ${W} ${H}`} className="kgx-svg" role="img" aria-label={`Knowledge graph: ${g.nodes.length} nodes, ${typed} relationships`}>
            {g.edges.map((e) => { const a = pos.get(e.source), b = pos.get(e.target); if (!a || !b) return null; const rel = e.type === 'relationship';
              // parallel edges between the same pair are drawn as separate curves so their labels stay readable
              const pair = [e.source, e.target].sort().join('|');
              const sibs = g.edges.filter((x) => [x.source, x.target].sort().join('|') === pair);
              const k = sibs.indexOf(e) - (sibs.length - 1) / 2;
              const dx = b.x - a.x, dy = b.y - a.y, len = Math.max(1, Math.hypot(dx, dy));
              const cx = (a.x + b.x) / 2 - (dy / len) * k * 46, cy = (a.y + b.y) / 2 + (dx / len) * k * 46;
              const d = `M${a.x},${a.y} Q${cx},${cy} ${b.x},${b.y}`;
              const lx = (a.x + 2 * cx + b.x) / 4, ly = (a.y + 2 * cy + b.y) / 4;
              return (
                <g key={e.id} className={rel ? 'kgx-edge rel' : 'kgx-edge'} onClick={() => rel && e.relationship_id && intel.relationship(e.relationship_id).then(setEdge)}>
                  <path d={d} fill="none" stroke={rel ? STATUS_COLOR[e.status ?? 'reported'] : '#5d6b94'} strokeWidth={rel ? 2.4 : 1.1} strokeDasharray={rel ? undefined : '4 4'} opacity={rel ? 0.95 : 0.55} />
                  {rel && <path d={d} fill="none" stroke="transparent" strokeWidth={14} />}
                  {rel && <text x={lx} y={ly - 4} className="kgx-elabel">{e.label}</text>}
                  <title>{e.label}{rel ? ` — ${e.status}, ${e.verification}, ${e.evidence_count} evidence (click for sources)` : ''}</title>
                </g>); })}
            {g.nodes.map((n) => { const p = pos.get(n.id)!; const c = n.id === g.center; const r = c ? 15 : n.type === 'country' ? 10 : 8 + Math.min(6, Math.sqrt(n.articles ?? 1));
              return (
                <g key={n.id} className={`kgx-node${sel?.id === n.id ? ' sel' : ''}`} transform={`translate(${p.x},${p.y})`} onClick={() => setSel(n)} onDoubleClick={() => recenter(n)} tabIndex={0}
                  onKeyDown={(e) => { if (e.key === 'Enter') recenter(n); }} role="button" aria-label={`${n.name} (${n.kind})`}>
                  <circle r={r + 6} fill={KIND_COLOR[n.kind] ?? '#94a3b8'} opacity={c ? 0.25 : 0.12} />
                  <circle r={r} fill="#0b1430" stroke={KIND_COLOR[n.kind] ?? '#94a3b8'} strokeWidth={c ? 3 : 2} />
                  <text y={r + 15} className={`kgx-label${c ? ' center' : ''}`}>{n.type === 'country' ? `${flagEmoji(n.iso2!)} ` : ''}{n.name}</text>
                </g>); })}
          </svg>
          <aside className="kgx-side">
            {sel && (
              <div>
                <div className="kmeta">{sel.kind}</div>
                <h4 className="kgx-title">{sel.type === 'country' ? `${flagEmoji(sel.iso2!)} ` : ''}{sel.name}</h4>
                <div className="flex flex-col gap-2 mt-2">
                  {sel.id !== g.center && <button className="nav-btn justify-start" onClick={() => recenter(sel)}>Center graph here</button>}
                  {sel.type === 'entity' && <button className="nav-btn justify-start" onClick={() => nav.openEntity(sel.entity_id!)}><User size={15} /> Open profile</button>}
                  {sel.type === 'country' && <button className="nav-btn justify-start" onClick={() => nav.openCountry(sel.iso2!)}><Globe2 size={15} /> Show on globe</button>}
                </div>
                <ul className="kgx-links">
                  {g.edges.filter((e) => e.source === sel.id || e.target === sel.id).map((e) => { const o = g.nodes.find((n) => n.id === (e.source === sel.id ? e.target : e.source)); return (
                    <li key={e.id}>{e.type === 'relationship' ? <StatusBadge s={e.status!} /> : <span className="kgs comention">co-mention</span>} {e.label} <b>{o?.name}</b></li>); })}
                </ul>
              </div>
            )}
            {edge && (
              <div className="kgx-evidence">
                <h4 className="kgx-title">{edge.subject.name} — {edge.label} — {edge.object.name}</h4>
                <div className="kmeta"><StatusBadge s={edge.status} /> <span title={VERIF_HELP[edge.verification]}>{edge.verification}</span> · confidence {edge.confidence}</div>
                <ul className="kev">{edge.evidence.map((e, i) => <li key={i}>{e.sentence ? <q>{e.sentence}</q> : e.source.name} <span className="kmeta">— {e.source.name}</span> {e.article && <a href={e.article.url} target="_blank" rel="noopener noreferrer">source <ExternalLink size={11} className="inline" /></a>}</li>)}</ul>
              </div>
            )}
            <p className="kmeta mt-3">Click a node to inspect, double-click (or Enter) to re-center. Click a solid edge for its evidence.</p>
          </aside>
        </div>
      )}
    </div>
  );
}
