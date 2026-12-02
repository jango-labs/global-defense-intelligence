import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { AlertTriangle, Bell, BellOff, Check, ExternalLink, Eye, KeyRound, Pencil, Plus, Trash2, X } from 'lucide-react';
import { ApiError, DOMAINS, intel, watchApi, watchLock, workspaceToken, type AlertOut, type EntitySummary, type ProcStatus, type WatchItem, type WatchList, type WatchListIn, type WatchPreview, type WatchTarget } from '../lib/api';
import type { NavHandlers } from './EntityProfile';

// Watch: global watchlists (countries, contractors, keywords, technologies, domains, regions) and the in-app alert inbox.
// Alerts always show the evidence status of the underlying record exactly as stored; nothing here promotes or infers a status.

export const STATUS_LABEL: Record<ProcStatus, string> = { confirmed: 'Confirmed', announced: 'Announced', reported: 'Reported', anticipated: 'Anticipated', signal: 'Signal' };
export const STATUS_HELP: Record<ProcStatus, string> = {
  confirmed: 'Stated by an official record (government, intergovernmental or statistics body)',
  announced: 'Stated by an official or company announcement of intent',
  reported: 'Stated in news reporting; not officially confirmed',
  anticipated: 'Planned: a tender, budget line or plan that is not yet an award',
  signal: 'Analytical inference from the data, not a procurement fact',
};
const STATUSES: ProcStatus[] = ['confirmed', 'announced', 'reported', 'anticipated', 'signal'];
const REGIONS = [['NORTH_AMERICA', 'North America'], ['EUROPE_NATO', 'Europe / NATO'], ['ASIA_PACIFIC', 'Asia-Pacific'], ['MIDDLE_EAST', 'Middle East'], ['AFRICA', 'Africa'], ['LATIN_AMERICA', 'Latin America']];
const TYPE_LABEL: Record<WatchTarget, string> = { country: 'Country', entity: 'Contractor / programme', keyword: 'Keyword', technology: 'Technology', domain: 'Domain', region: 'Region' };
const TRIGGER_LABEL: Record<string, string> = { new: 'New', status_up: 'Status upgraded', deadline_near: 'Deadline near' };
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const money = (a: AlertOut) => a.amount_text ? a.amount_text : a.amount != null && a.currency ? `${a.amount.toLocaleString()} ${a.currency}` : null;

type Props = { onClose: () => void; nav: NavHandlers; countries: { iso2: string; name: string }[]; compact: boolean; reducedMotion: boolean; onCount: (n: number) => void; seed?: WatchItem | null };

export function WatchPanel(p: Props) {
  const [tab, setTab] = useState<'alerts' | 'lists'>('alerts');
  const [lists, setLists] = useState<WatchList[] | null>(null);
  const [alerts, setAlerts] = useState<AlertOut[] | null>(null);
  const [showSeen, setShowSeen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [writable, setWritable] = useState(true);
  const [token, setToken] = useState('');
  const [unlocked, setUnlocked] = useState(!!workspaceToken.get());
  const [privatePath, setPrivatePath] = useState<string | null>(null);
  const [locked, setLocked] = useState(watchLock.get());
  const [editing, setEditing] = useState<{ id: number | null; draft: WatchListIn } | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = useCallback(() => {
    watchApi.lists().then((r) => setLists(r.lists)).catch((e: ApiError) => setErr(e.message));
    watchApi.alerts(showSeen ? 'all' : 'new').then((r) => { setAlerts(r.alerts); p.onCount(r.new); }).catch((e: ApiError) => setErr(e.message));
  }, [showSeen]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload(); }, [reload]);
  // Trusted device: on the verified private (Tailscale) path the server issues an HttpOnly session cookie, so there is no password prompt. Nothing secret is stored in the page.
  useEffect(() => {
    watchApi.status().then(async (s) => {
      setWritable(s.writable); setPrivatePath(s.private_path);
      if (!s.writable || workspaceToken.get()) return;
      if (s.trusted_session && s.private_path && !watchLock.get()) { setUnlocked(true); return; }
      if (s.private_path && !watchLock.get()) { try { await watchApi.session(); setUnlocked(true); } catch { /* not trusted: the token field stays available */ } }
    }).catch(() => undefined);
  }, []);
  useEffect(() => { if (p.seed) { setTab('lists'); setEditing({ id: null, draft: blank([p.seed]) }); } }, [p.seed]);

  const unlock = async () => {
    setErr(null);
    if (await watchApi.check(token.trim())) { workspaceToken.set(token.trim()); setToken(''); setUnlocked(true); } else setErr('The workspace token was not accepted.');
  };
  const unlockDevice = async () => {
    setErr(null);
    try { await watchApi.session(); watchLock.set(false); setLocked(false); setUnlocked(true); } catch (e) { setErr((e as ApiError).message); }
  };
  const lockDevice = async () => {
    try { await watchApi.lockDevice(); } catch { /* the cookie may already be gone */ }
    workspaceToken.set(''); watchLock.set(true); setLocked(true); setUnlocked(false);
  };
  const revokeAll = async () => {
    if (!window.confirm('Sign out every trusted device? Each will need to be trusted again from the private network.')) return;
    await act(async () => { await watchApi.revokeAll(); workspaceToken.set(''); watchLock.set(true); setLocked(true); setUnlocked(false); });
  };
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await fn(); reload(); } catch (e) {
      const ae = e as ApiError;
      if (ae.status === 401) { workspaceToken.set(''); setUnlocked(false); }
      setErr(ae.message);
    } finally { setBusy(false); }
  };

  const unseen = alerts?.filter((a) => a.state === 'new').length ?? 0;
  const lock = writable && !unlocked;

  return (
    <motion.aside className="ask-panel watch-panel glass" aria-label="Watch" initial={{ x: p.compact ? 0 : -30, y: p.compact ? 30 : 0, opacity: 0 }} animate={{ x: 0, y: 0, opacity: 1 }}
      exit={{ x: p.compact ? 0 : -30, y: p.compact ? 30 : 0, opacity: 0 }} transition={{ type: 'spring', stiffness: 260, damping: 30 }}>
      <div className="ask-head">
        <span className="ask-mark watch-mark" aria-hidden><Eye size={18} /></span>
        <div className="min-w-0 flex-1">
          <h2 className="glass-title m-0">Watch</h2>
          <div className="ask-sub">Watchlists and alerts across every country and market</div>
        </div>
        <button className="nav-btn" style={{ height: 34 }} onClick={p.onClose} aria-label="Close Watch"><X size={18} /></button>
      </div>
      <div className="watch-tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'alerts'} className={tab === 'alerts' ? 'on' : ''} onClick={() => setTab('alerts')}><Bell size={14} /> Alerts{unseen > 0 && <span className="watch-badge">{unseen}</span>}</button>
        <button role="tab" aria-selected={tab === 'lists'} className={tab === 'lists' ? 'on' : ''} onClick={() => setTab('lists')}><Eye size={14} /> Watchlists{lists ? ` (${lists.length})` : ''}</button>
      </div>
      <div className="ask-scroll overflow-y-auto">
        {err && <div className="ask-error" role="alert"><AlertTriangle size={16} /> <span>{err}</span></div>}
        {!writable && <div className="ask-note"><KeyRound size={14} /> Editing is disabled on this server (no workspace token is configured). Existing watchlists and alerts remain readable.</div>}
        {lock && (
          <div className="watch-unlock">
            <KeyRound size={14} />
            <input type="password" autoComplete="off" placeholder="Workspace token to edit watchlists" value={token} onChange={(e) => setToken(e.target.value)} aria-label="Workspace token"
              onKeyDown={(e) => { if (e.key === 'Enter') void unlock(); }} />
            <button className="nav-btn" onClick={() => void unlock()} disabled={!token.trim()}>Unlock</button>
            {privatePath && locked && <button className="nav-btn" onClick={() => void unlockDevice()} title="This device is on your private network">Unlock this device</button>}
          </div>
        )}
        {unlocked && writable && (
          <div className="watch-trust" data-testid="watch-trust"><Check size={13} /> Unlocked{privatePath ? ' on this trusted device' : ''}
            <span className="flex-1" />
            <button className="nav-btn" onClick={() => void lockDevice()} title="Lock the Watchlist on this device">Lock</button>
            {privatePath && <button className="nav-btn" onClick={() => void revokeAll()} title="Revoke every trusted device">Sign out all devices</button>}
          </div>
        )}
        <Legend />
        {tab === 'alerts' && (
          <>
            <div className="watch-bar">
              <label className="watch-check"><input type="checkbox" checked={showSeen} onChange={(e) => setShowSeen(e.target.checked)} /> Include seen</label>
              <span className="flex-1" />
              {unlocked && unseen > 0 && <button className="nav-btn" disabled={busy} onClick={() => void act(() => watchApi.setState([], 'seen', true))}><Check size={14} /> Mark all seen</button>}
            </div>
            {alerts === null && <div className="ask-loading">Loading alerts…</div>}
            {alerts?.length === 0 && (
              <div className="watch-empty">
                {lists?.length ? 'No alerts yet. New matching procurement events and reports appear here after each ingest cycle; history is not back-filled into alerts.'
                  : 'Create a watchlist to be alerted about the countries, contractors, programmes, technologies or keywords you follow.'}
              </div>
            )}
            <ul className="watch-alerts">
              {alerts?.map((a) => (
                <li key={a.id} className={`watch-alert ${a.state}`}>
                  <div className="watch-alert-top">
                    {a.status ? <span className={`kgs ${a.status}`} title={STATUS_HELP[a.status]}>{STATUS_LABEL[a.status]}</span> : <span className="kgs reference" title="A news report matched your watchlist; it is not a procurement record">Media report</span>}
                    <span className="kmeta">{TRIGGER_LABEL[a.trigger] ?? a.trigger}{a.trigger === 'status_up' && a.detail.from ? `: ${a.detail.from} → ${a.detail.to}` : ''}</span>
                    <span className="flex-1" />
                    <span className="kmeta">{when(a.created_at)}</span>
                  </div>
                  <div className="watch-alert-title">{a.title}</div>
                  <div className="watch-alert-meta">
                    <span>{a.watchlist}</span>
                    {a.detail.buyer && <span>buyer {a.detail.buyer}</span>}
                    {money(a) && <span>{money(a)}{a.currency_ambiguous || (!a.currency && a.amount_text) ? ' (currency not specified)' : ''}</span>}
                    {a.source && <span>{a.source}</span>}
                    {a.detail.deadline && <span>deadline {new Date(a.detail.deadline).toLocaleDateString()}</span>}
                  </div>
                  <div className="watch-chips">{a.matched.map((m) => <span key={m} className="watch-chip">{chipLabel(m, p.countries, lists)}</span>)}</div>
                  <div className="watch-alert-actions">
                    {a.url && <a className="nav-btn" href={a.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} /> Source</a>}
                    {unlocked && a.state === 'new' && <button className="nav-btn" disabled={busy} onClick={() => void act(() => watchApi.setState([a.id], 'seen'))}><Check size={14} /> Seen</button>}
                    {unlocked && a.state !== 'dismissed' && <button className="nav-btn" disabled={busy} onClick={() => void act(() => watchApi.setState([a.id], 'dismissed'))}><BellOff size={14} /> Dismiss</button>}
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
        {tab === 'lists' && (
          editing ? (
            <ListEditor key={editing.id ?? 'new'} initial={editing.draft} id={editing.id} countries={p.countries} busy={busy} onCancel={() => setEditing(null)}
              onSave={(d) => act(async () => { if (editing.id) await watchApi.update(editing.id, d); else await watchApi.create(d); setEditing(null); })} />
          ) : (
            <>
              <div className="watch-bar">
                <span className="kmeta">Alerts start from the moment a watchlist is saved; they never replay history.</span>
                <span className="flex-1" />
                {unlocked && <button className="nav-btn" onClick={() => setEditing({ id: null, draft: blank([]) })}><Plus size={14} /> New watchlist</button>}
              </div>
              {lists === null && <div className="ask-loading">Loading watchlists…</div>}
              {lists?.length === 0 && <div className="watch-empty">No watchlists yet.</div>}
              {lists?.map((l) => <ListCard key={l.id} l={l} countries={p.countries} nav={p.nav} unlocked={unlocked} busy={busy}
                onEdit={() => setEditing({ id: l.id, draft: { name: l.name, description: l.description, items: l.items, triggers: l.rule?.triggers ?? ['new', 'status_up'], min_status: l.rule?.min_status ?? 'anticipated', include_articles: l.rule?.include_articles ?? true, enabled: l.rule?.enabled ?? true } })}
                onDelete={() => { if (confirm(`Delete the watchlist “${l.name}” and its alerts?`)) void act(() => watchApi.remove(l.id)); }} />)}
            </>
          )
        )}
      </div>
    </motion.aside>
  );
}

const blank = (items: WatchItem[]): WatchListIn => ({ name: '', description: null, items, triggers: ['new', 'status_up'], min_status: 'anticipated', include_articles: true, enabled: true });

function chipLabel(m: string, countries: { iso2: string; name: string }[], lists: WatchList[] | null) {
  const [t, ref] = [m.slice(0, m.indexOf(':')), m.slice(m.indexOf(':') + 1)];
  if (t === 'country') return countries.find((c) => c.iso2 === ref)?.name ?? ref;
  if (t === 'entity') { for (const l of lists ?? []) { const it = l.items.find((i) => i.target_type === 'entity' && i.target_ref === ref); if (it?.label) return it.label; } return `entity ${ref}`; }
  if (t === 'region') return REGIONS.find((r) => r[0] === ref)?.[1] ?? ref;
  return ref;
}

function Legend() {
  const [open, setOpen] = useState(false);
  return (
    <div className="watch-legend">
      <button className="watch-legend-btn" onClick={() => setOpen((v) => !v)} aria-expanded={open}>{open ? 'Hide' : 'What do the evidence labels mean?'}</button>
      {open && <div className="ask-legend">{STATUSES.map((s) => <div key={s}><span className={`kgs ${s}`}>{STATUS_LABEL[s]}</span> {STATUS_HELP[s]}</div>)}</div>}
    </div>
  );
}

function ListCard({ l, countries, nav, unlocked, busy, onEdit, onDelete }: { l: WatchList; countries: { iso2: string; name: string }[]; nav: NavHandlers; unlocked: boolean; busy: boolean; onEdit: () => void; onDelete: () => void }) {
  const [pv, setPv] = useState<WatchPreview | null>(null);
  const [pvErr, setPvErr] = useState(false);
  return (
    <div className="watch-card">
      <div className="watch-card-top">
        <b>{l.name}</b>
        {l.unseen > 0 && <span className="watch-badge">{l.unseen}</span>}
        {l.rule && !l.rule.enabled && <span className="kmeta">paused</span>}
        {l.rule && !l.rule.armed && <span className="kmeta" title="Alerting begins at the next ingest cycle">arming at next cycle</span>}
        <span className="flex-1" />
        {unlocked && <><button className="nav-btn" disabled={busy} onClick={onEdit} aria-label={`Edit ${l.name}`}><Pencil size={14} /></button>
          <button className="nav-btn" disabled={busy} onClick={onDelete} aria-label={`Delete ${l.name}`}><Trash2 size={14} /></button></>}
      </div>
      {l.description && <div className="kmeta">{l.description}</div>}
      <div className="watch-chips">
        {l.items.length === 0 && <span className="kmeta">No items yet</span>}
        {l.items.map((i) => (
          <button key={i.target_type + i.target_ref} className="watch-chip" title={TYPE_LABEL[i.target_type]}
            onClick={() => { if (i.target_type === 'entity') nav.openEntity(Number(i.target_ref)); else if (i.target_type === 'country') nav.openCountry(i.target_ref); }}>
            {i.label || chipLabel(`${i.target_type}:${i.target_ref}`, countries, null)}<em>{TYPE_LABEL[i.target_type]}</em>
          </button>
        ))}
      </div>
      <div className="watch-card-foot">
        <span className="kmeta">{l.rule ? `${l.rule.triggers.map((t) => TRIGGER_LABEL[t] ?? t).join(', ')} · min. ${STATUS_LABEL[l.rule.min_status].toLowerCase()}${l.rule.include_articles ? ' · incl. news' : ''}` : ''}</span>
        <span className="flex-1" />
        <button className="nav-btn" onClick={() => { setPvErr(false); watchApi.preview(l.id).then(setPv).catch(() => setPvErr(true)); }}>Preview 30 days</button>
      </div>
      {pvErr && <div className="kmeta">Preview unavailable.</div>}
      {pv && <div className="watch-preview">Would have matched <b>{pv.events}</b> procurement record{pv.events === 1 ? '' : 's'}
        {pv.events_by_status && Object.keys(pv.events_by_status).length > 0 && <> ({STATUSES.filter((s) => pv.events_by_status![s]).map((s) => `${pv.events_by_status![s]} ${s}`).join(', ')})</>} and <b>{pv.articles}</b> news report{pv.articles === 1 ? '' : 's'} in {pv.days} days.</div>}
    </div>
  );
}

function ListEditor({ initial, id, countries, busy, onSave, onCancel }: { initial: WatchListIn; id: number | null; countries: { iso2: string; name: string }[]; busy: boolean; onSave: (d: WatchListIn) => void; onCancel: () => void }) {
  const [d, setD] = useState<WatchListIn>(initial);
  const [type, setType] = useState<WatchTarget>('country');
  const [val, setVal] = useState('');
  const [hits, setHits] = useState<EntitySummary[]>([]);
  const acRef = useRef<AbortController | null>(null);
  const sortedCountries = useMemo(() => [...countries].sort((a, b) => a.name.localeCompare(b.name)), [countries]);

  useEffect(() => {
    acRef.current?.abort();
    if (type !== 'entity' || val.trim().length < 2) { setHits([]); return; }
    const ac = new AbortController(); acRef.current = ac;
    const t = setTimeout(() => intel.entities(val.trim(), undefined, 8, ac.signal).then(setHits).catch(() => undefined), 200);
    return () => { clearTimeout(t); ac.abort(); };
  }, [type, val]);

  const add = (it: WatchItem) => { if (!d.items.some((x) => x.target_type === it.target_type && x.target_ref === it.target_ref) && d.items.length < 40) setD({ ...d, items: [...d.items, it] }); setVal(''); setHits([]); };
  const addTyped = () => {
    const v = val.trim();
    if (!v) return;
    if (type === 'keyword' || type === 'technology') { if (v.length >= 3) add({ target_type: type, target_ref: v.toLowerCase(), label: v }); }
  };
  const toggleTrigger = (t: string) => setD({ ...d, triggers: d.triggers.includes(t) ? d.triggers.filter((x) => x !== t) : [...d.triggers, t] });
  const valid = d.name.trim().length > 0 && d.items.length > 0 && d.triggers.length > 0;

  return (
    <div className="watch-editor">
      <h3 className="ask-label" style={{ marginTop: 0 }}>{id ? 'Edit watchlist' : 'New watchlist'}</h3>
      <input className="watch-input" placeholder="Name (e.g. Eastern Europe air defence)" maxLength={80} value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} aria-label="Watchlist name" />
      <div className="ask-label">Watch for</div>
      <div className="watch-add">
        <select value={type} onChange={(e) => { setType(e.target.value as WatchTarget); setVal(''); }} aria-label="Item type">
          {(Object.keys(TYPE_LABEL) as WatchTarget[]).map((t) => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}
        </select>
        {type === 'country' && <select value="" onChange={(e) => { const c = sortedCountries.find((x) => x.iso2 === e.target.value); if (c) add({ target_type: 'country', target_ref: c.iso2, label: c.name }); }} aria-label="Choose country">
          <option value="">Choose a country…</option>{sortedCountries.map((c) => <option key={c.iso2} value={c.iso2}>{c.name}</option>)}</select>}
        {type === 'domain' && <select value="" onChange={(e) => { const x = DOMAINS.find((q) => q.key === e.target.value); if (x) add({ target_type: 'domain', target_ref: x.key, label: x.label }); }} aria-label="Choose domain">
          <option value="">Choose a domain…</option>{DOMAINS.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</select>}
        {type === 'region' && <select value="" onChange={(e) => { const x = REGIONS.find((q) => q[0] === e.target.value); if (x) add({ target_type: 'region', target_ref: x[0], label: x[1] }); }} aria-label="Choose region">
          <option value="">Choose a region…</option>{REGIONS.map((x) => <option key={x[0]} value={x[0]}>{x[1]}</option>)}</select>}
        {(type === 'keyword' || type === 'technology' || type === 'entity') && (
          <input className="watch-input" value={val} onChange={(e) => setVal(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') addTyped(); }}
            placeholder={type === 'entity' ? 'Search contractors, programmes, platforms…' : type === 'technology' ? 'e.g. hypersonic, counter-drone' : 'Keyword or phrase (3+ characters)'} aria-label="Item value" />
        )}
        {(type === 'keyword' || type === 'technology') && <button className="nav-btn" onClick={addTyped} disabled={val.trim().length < 3}>Add</button>}
      </div>
      {type === 'entity' && hits.length > 0 && (
        <ul className="watch-hits">{hits.map((h) => <li key={h.id}><button onClick={() => add({ target_type: 'entity', target_ref: String(h.id), label: h.name })}>{h.name} <em>{h.kind}</em></button></li>)}</ul>
      )}
      <div className="watch-chips" style={{ marginTop: 8 }}>
        {d.items.map((i) => (
          <span key={i.target_type + i.target_ref} className="watch-chip">{i.label || chipLabel(`${i.target_type}:${i.target_ref}`, countries, null)}<em>{TYPE_LABEL[i.target_type]}</em>
            <button aria-label={`Remove ${i.label ?? i.target_ref}`} onClick={() => setD({ ...d, items: d.items.filter((x) => x !== i) })}><X size={11} /></button></span>
        ))}
      </div>
      <div className="ask-label">Alert me when</div>
      <div className="watch-opts">
        {Object.entries(TRIGGER_LABEL).map(([k, v]) => <label key={k} className="watch-check"><input type="checkbox" checked={d.triggers.includes(k)} onChange={() => toggleTrigger(k)} /> {v}</label>)}
        <label className="watch-check"><input type="checkbox" checked={d.include_articles} onChange={(e) => setD({ ...d, include_articles: e.target.checked })} /> Include matching news reports</label>
      </div>
      <div className="watch-opts">
        <label className="watch-check">Lowest evidence level
          <select value={d.min_status} onChange={(e) => setD({ ...d, min_status: e.target.value as ProcStatus })} aria-label="Lowest evidence level">
            {[...STATUSES].reverse().map((s) => <option key={s} value={s}>{STATUS_LABEL[s]} and above</option>)}
          </select></label>
        <label className="watch-check"><input type="checkbox" checked={d.enabled} onChange={(e) => setD({ ...d, enabled: e.target.checked })} /> Alerts on</label>
      </div>
      <div className="watch-alert-actions" style={{ marginTop: 12 }}>
        <button className="nav-btn primary" disabled={!valid || busy} onClick={() => onSave({ ...d, name: d.name.trim() })}>{id ? 'Save changes' : 'Create watchlist'}</button>
        <button className="nav-btn" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
