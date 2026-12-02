// Typed client for the GDI read API. Every call fails loudly (ApiError) so the UI can show an honest
// "unavailable" state; nothing here ever substitutes placeholder content.

export type DomainKey = 'air' | 'land' | 'sea' | 'space' | 'cyber_ai';
export const DOMAINS: { key: DomainKey; label: string; long: string }[] = [
  { key: 'air', label: 'Air', long: 'Air' },
  { key: 'land', label: 'Land', long: 'Land' },
  { key: 'sea', label: 'Sea', long: 'Sea' },
  { key: 'space', label: 'Space', long: 'Space' },
  { key: 'cyber_ai', label: 'Cyber & AI', long: 'Cyber & AI' },
];

export type Freshness = 'day' | 'week' | 'none';

export interface CountryStatus { iso2: string; status: Freshness; count_24h: number; count_7d: number; count_window: number; last_published_at: string | null }
export interface GlobeStatus { generated_at: string; last_ingest_at: string | null; fresh_hours: number; recent_days: number; max_count: number; countries: CountryStatus[] }

export interface ArticleCountry { iso2: string; name: string; role: 'primary' | 'mentioned' }
export interface Article {
  id: number;
  title: string;
  url: string;
  source: { id: number; name: string; kind: 'journalism' | 'official' | 'analysis' };
  published_at: string;
  summary: string | null;
  summary_kind: 'ai' | 'feed' | null;
  image_url: string | null;
  domains: DomainKey[];
  countries: ArticleCountry[];
  scope: 'national' | 'multinational' | 'regional' | 'global' | null;
  article_type: string | null;
  relevance: number | null;
  classification_status: 'pending' | 'classified' | 'uncertain';
  entities?: { id: number; name: string; kind: string }[];
}
export interface Page<T> { items: T[]; total: number; offset: number; limit: number; has_more: boolean }

export interface CountrySummary {
  iso2: string; name: string; region: string;
  total_recent: number; last_published_at: string | null; window_days: number;
  domains: { key: DomainKey; count: number }[];
}
export interface Stats { countries_with_news: number; articles_24h: number; articles_total: number; sources_active: number; sources_total: number; last_ingest_at: string | null }
export interface SourceInfo { id: number; name: string; kind: string; homepage: string; access: string; enabled: boolean; health: string; last_success_at: string | null; last_error: string | null; articles_7d: number }

export interface ArticleQuery { domain?: DomainKey | null; offset?: number; limit?: number; since?: string; until?: string; source_id?: number | null; sort?: 'latest' | 'relevance'; q?: string; country?: string; region?: string }

export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try { res = await fetch(path, { signal, headers: { Accept: 'application/json' } }); }
  catch (e) { if ((e as Error).name === 'AbortError') throw e; throw new ApiError(0, 'The intelligence service is not reachable.'); }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const b = await res.json(); if (b?.detail && typeof b.detail === 'string') msg = b.detail; } catch { /* ignore */ }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

const qs = (o: Record<string, unknown>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const api = {
  globe: (mode: 'recency' | 'volume', s?: AbortSignal) => get<GlobeStatus>(`/api/globe/status${qs({ mode })}`, s),
  stats: (s?: AbortSignal) => get<Stats>('/api/stats', s),
  latest: (limit = 20, s?: AbortSignal) => get<Article[]>(`/api/news/latest${qs({ limit })}`, s),
  country: (iso2: string, s?: AbortSignal, period?: { since: string; until: string }) => get<CountrySummary>(`/api/countries/${iso2}/summary${period ? `?since=${encodeURIComponent(period.since)}&until=${encodeURIComponent(period.until)}` : ''}`, s),
  countryArticles: (iso2: string, q: ArticleQuery, s?: AbortSignal) => get<Page<Article>>(`/api/countries/${iso2}/articles${qs({ ...q })}`, s),
  article: (id: number, s?: AbortSignal) => get<Article>(`/api/articles/${id}`, s),
  sources: (s?: AbortSignal) => get<SourceInfo[]>('/api/sources', s),
};

export function timeAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return '—';
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  const d = Math.floor(s / 86400);
  return d < 30 ? `${d}d ago` : new Date(iso).toLocaleDateString();
}

export function flagEmoji(iso2: string): string {
  if (!/^[A-Z]{2}$/.test(iso2) || iso2.startsWith('X')) return '🌐';
  return String.fromCodePoint(...[...iso2].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

// ---------------- connected intelligence ----------------
export type EntityKind = 'contractor' | 'agency' | 'service' | 'program' | 'platform' | 'technology' | 'contract_vehicle';
export interface EntityRef { id: number; name: string; kind: EntityKind }
export interface EntitySummary extends EntityRef { origin: 'reference' | 'extracted'; article_count: number }
export type RelStatus = 'confirmed' | 'reported' | 'anticipated' | 'reference';
export interface NodeRef { type: 'entity' | 'country'; id?: number; iso2?: string; name: string; kind?: EntityKind }
export interface RelOut { id: number; predicate: string; label: string; direction: 'in' | 'out'; other: NodeRef; status: RelStatus; confidence: number;
  verification: string; evidence_count: number; source_count: number; first_seen: string | null; last_seen: string | null }
export interface ArticleBrief { id: number; title: string; url: string; source: string; source_kind: string; published_at: string; primary_iso2: string | null }
export interface ContractOut { id: number; kind: 'award' | 'procurement'; status: RelStatus; role: string; contractor: NodeRef | null; customer: NodeRef | null;
  item: NodeRef | null; value_text: string | null; announced_at: string; sentence: string; article: ArticleBrief }
export interface CoMention { id: number; name: string; kind: EntityKind; articles: number }
export interface EntityProfile extends EntitySummary {
  aliases: string[]; confidence: number; hq: { iso2: string; name: string; basis: string } | null; parent: EntitySummary | null; subsidiaries: EntitySummary[];
  first_seen: string | null; last_seen: string | null; relationships: RelOut[]; contracts: ContractOut[];
  countries: { typed: { iso2: string; name: string; basis: string[] }[]; coverage: { iso2: string; name: string; articles: number }[] };
  co_mentions: { organisations: CoMention[]; programs_platforms: CoMention[]; technologies: CoMention[] };
  activity: { week: string; articles: number }[]; recent_articles: ArticleBrief[]; notes: string;
}
export interface Evidence { method: string; status: string; confidence: number; sentence: string | null; observed_at: string | null;
  article: { id: number; title: string; url: string } | null; source: { name: string; kind: string } }
export interface RelationshipDetail { id: number; subject: NodeRef; predicate: string; label: string; object: NodeRef; status: RelStatus; confidence: number;
  verification: string; first_seen: string | null; last_seen: string | null; evidence: Evidence[] }
export interface GraphNode { id: string; type: 'entity' | 'country'; entity_id?: number; iso2?: string; name: string; kind: string; articles?: number }
export interface GraphEdge { id: string; source: string; target: string; type: 'relationship' | 'co_mention'; label: string; predicate?: string; status?: RelStatus;
  confidence?: number; verification?: string; evidence_count?: number; relationship_id?: number; articles?: number }
export interface GraphData { center: string | null; nodes: GraphNode[]; edges: GraphEdge[] }
export interface TimelineData { days: string[]; countries: Record<string, number[]>; totals: number[]; data_starts: string | null }
export interface EntityGeo { entity: EntitySummary; countries: { iso2: string; articles: number; last_published_at: string; typed_relationship: boolean }[]; hq_iso2: string | null }

const qs2 = (o: Record<string, unknown>) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v)); const s = p.toString(); return s ? `?${s}` : ''; };
export const intel = {
  timeline: (since: string, until: string, s?: AbortSignal) => get<TimelineData>(`/api/timeline${qs2({ since, until })}`, s),
  entities: (q: string, kind?: EntityKind, limit = 12, s?: AbortSignal) => get<EntitySummary[]>(`/api/entities${qs2({ q, kind, limit })}`, s),
  entity: (id: number, s?: AbortSignal) => get<EntityProfile>(`/api/entities/${id}`, s),
  entityArticles: (id: number, offset = 0, limit = 10, s?: AbortSignal) => get<Page<Article>>(`/api/entities/${id}/articles${qs2({ offset, limit })}`, s),
  entityGeo: (id: number, s?: AbortSignal) => get<EntityGeo>(`/api/entities/${id}/geo`, s),
  graph: (p: { entity?: number; country?: string; comentions?: boolean; min_confidence?: number }, s?: AbortSignal) => get<GraphData>(`/api/graph${qs2(p)}`, s),
  relationship: (id: number, s?: AbortSignal) => get<RelationshipDetail>(`/api/relationships/${id}`, s),
};

// ---------- Ask GDI ----------
export type AskBasis = 'confirmed' | 'reported' | 'anticipated' | 'analysis';
export interface AskPoint { text: string; citations: string[]; basis: AskBasis }
export interface AskSource {
  id: string; type: 'article' | 'contract' | 'relationship' | 'statistic'; title?: string; url?: string; source?: string; published_at?: string; date?: string;
  official?: boolean; status?: string; verification?: string; summary?: string; summary_kind?: string; text?: string;
  contractor?: string; contractor_id?: number; customer?: string; customer_id?: number; customer_iso2?: string; item?: string; item_id?: number; value_text?: string;
  subject?: string; predicate?: string; object?: string; relationship_id?: number; article_id?: number; countries?: string[]; metric?: string; period?: string;
}
export interface AskScope { countries: string[]; regions: string[]; domains: string[]; entities: number[]; entity_names: Record<string, string>; since: string | null;
  until: string | null; period_label: string | null; intents: string[]; keywords: string[]; inherited: string[]; technologies: string[] }
export interface AskResult {
  run_id?: number; question: string; scope: AskScope; period_label: string; generated_at: string;
  answer: { summary: string | null; summary_citations: string[]; findings: AskPoint[]; analysis: AskPoint[]; gaps: string[]; follow_ups: string[]; insufficient: boolean };
  sources: AskSource[]; related_sources: AskSource[];
  navigation: { countries: string[]; entities: { id: number; name: string }[] };
  meta: { provider: string; model: string | null; ms: number; outcome: string; evidence_counts: Record<string, number>; cached?: boolean;
    validation: { dropped: number; downgraded: number; summary_replaced: boolean }; searched: { relaxed: string[] } & Record<string, unknown> };
}
export const askApi = {
  suggestions: (s?: AbortSignal) => get<{ suggestions: string[] }>('/api/ask/suggestions', s),
  ask: async (question: string, context: Partial<AskScope> | null, signal?: AbortSignal): Promise<AskResult> => {
    let res: Response;
    try {
      res = await fetch('/api/ask', { method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ question, context }) });
    } catch (e) { if ((e as Error).name === 'AbortError') throw e; throw new ApiError(0, 'The intelligence service is not reachable.'); }
    if (!res.ok) {
      let msg = `Ask GDI failed (${res.status})`;
      try { const b = await res.json(); if (typeof b?.detail === 'string') msg = b.detail; else if (Array.isArray(b?.detail)) msg = 'Please enter a question between 3 and 500 characters.'; } catch { /* ignore */ }
      throw new ApiError(res.status, msg);
    }
    return res.json();
  },
  reportUrl: (runId: number) => `/api/ask/runs/${runId}/report`,
};

// ---------- Phase 5: watchlists, alerts, procurement events ----------
export type ProcStatus = 'confirmed' | 'announced' | 'reported' | 'anticipated' | 'signal';
export type WatchTarget = 'country' | 'entity' | 'keyword' | 'technology' | 'domain' | 'region';
export interface WatchItem { id?: number; target_type: WatchTarget; target_ref: string; label?: string | null }
export interface WatchRule { enabled: boolean; triggers: string[]; min_status: ProcStatus; include_articles: boolean; armed: boolean; last_evaluated_at: string | null }
export interface WatchList { id: number; name: string; description: string | null; created_at: string; unseen: number; items: WatchItem[]; rule: WatchRule | null }
export interface WatchListIn { name: string; description?: string | null; items: WatchItem[]; triggers: string[]; min_status: ProcStatus; include_articles: boolean; enabled: boolean }
export interface AlertOut {
  id: number; watchlist_id: number; watchlist: string; trigger: 'new' | 'status_up' | 'deadline_near'; title: string; matched: string[]; status: ProcStatus | null;
  state: 'new' | 'seen' | 'dismissed'; created_at: string; event_id: number | null; article_id: number | null; url?: string | null; source?: string;
  amount_text?: string | null; currency?: string | null; amount?: number | null; currency_ambiguous?: boolean; announced_at?: string;
  detail: { kind?: string; stage?: string; buyer?: string | null; from?: string; to?: string; reason?: string; deadline?: string; article_type?: string };
}
export interface WatchPreview { days: number; events: number; events_by_status?: Record<string, number>; articles: number }

// The workspace token is never persisted: it lives in memory for this page only (a token typed on an untrusted path). Trusted devices use an HttpOnly cookie instead.
try { localStorage.removeItem('gdi.workspace.token'); } catch { /* storage unavailable */ }   // purge a token stored by earlier versions
let memToken = '';
export const workspaceToken = { get: () => memToken, set: (t: string) => { memToken = t; } };
const LOCK_FLAG = 'gdi.watch.locked';   // not a secret: only remembers that the user chose to lock this device
export const watchLock = {
  get: () => { try { return localStorage.getItem(LOCK_FLAG) === '1'; } catch { return false; } },
  set: (v: boolean) => { try { v ? localStorage.setItem(LOCK_FLAG, '1') : localStorage.removeItem(LOCK_FLAG); } catch { /* ignore */ } },
};

async function send<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T> {
  let res: Response;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (workspaceToken.get()) headers.Authorization = `Bearer ${workspaceToken.get()}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  try { res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch { throw new ApiError(0, 'The intelligence service is not reachable.'); }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const b = await res.json(); if (typeof b?.detail === 'string') msg = b.detail; else if (Array.isArray(b?.detail)) msg = 'Some fields are not valid.'; } catch { /* ignore */ }
    throw new ApiError(res.status, res.status === 401 ? 'The workspace token was not accepted.' : msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const watchApi = {
  status: (s?: AbortSignal) => get<{ writable: boolean; private_path: string | null; trusted_session: boolean }>('/api/watch/status', s),
  session: () => send<{ trusted_session: boolean; private_path: string }>('POST', '/api/watch/session'),
  lockDevice: () => send<{ trusted_session: boolean }>('POST', '/api/watch/session/lock'),
  revokeAll: () => send<{ trusted_session: boolean }>('POST', '/api/watch/session/revoke-all'),
  lists: (s?: AbortSignal) => get<{ lists: WatchList[] }>('/api/watch/lists', s),
  alerts: (state: 'new' | 'seen' | 'all' = 'new', s?: AbortSignal) => get<{ alerts: AlertOut[]; new: number }>(`/api/watch/alerts?state=${state}&limit=100`, s),
  preview: (id: number, days = 30, s?: AbortSignal) => get<WatchPreview>(`/api/watch/lists/${id}/preview?days=${days}`, s),
  check: async (token: string) => { try { return (await fetch('/api/watch/auth', { headers: { Authorization: `Bearer ${token}` } })).ok; } catch { return false; } },
  create: (b: WatchListIn) => send<WatchList>('POST', '/api/watch/lists', b),
  update: (id: number, b: WatchListIn) => send<WatchList>('PUT', `/api/watch/lists/${id}`, b),
  remove: (id: number) => send<void>('DELETE', `/api/watch/lists/${id}`),
  setState: (ids: number[], state: 'seen' | 'dismissed' | 'new', all_new = false) => send<{ updated: number }>('POST', '/api/watch/alerts/state', { ids, state, all_new }),
  evaluate: () => send<{ created: number }>('POST', '/api/watch/evaluate'),
};

// ---------- Phase 5B: international procurement and budgets ----------
export interface MarketSource { key: string; name: string; licence: string | null; attribution: string | null; events: number; countries: number; latest: string | null }
export interface MarketOverview {
  countries: { iso2: string; n: number; confirmed: number; anticipated: number; reported: number }[];
  budget: { iso2: string; year: number; usd_m: number | null; gdp_pct: number | null }[];
  total_events: number; events_with_official_evidence: number; non_us_events: number; countries_with_official_records: number; budget_countries: number;
  sources: MarketSource[];
}
export interface MarketCountry {
  iso2: string; name: string; total: number; by_status: Record<string, number>; by_stage: Record<string, number>; coverage: string;
  sources: { key: string; name: string; attribution: string | null; licence: string | null; events: number; latest: string | null }[];
  top_suppliers: { id: number | null; name: string; events: number }[];
  budget: Record<string, { unit: string; basis: string | null; points: { year: number; value: number }[] }>; budget_attribution: string | null;
  source_coverage: CoverageSource[];
}
export interface CoverageSource { key: string; name: string; kind: string; access: string; language: string; state: string; newest_at: string | null }
export interface Coverage {
  sources: number; automated_sources: number; by_state: Record<string, number>; countries_with_adopted_source: number; countries_total: number; countries_with_fresh_source: number;
  us_share_of_automated_sources: number; by_region: { region: string; countries: number; sources: number }[]; states: Record<string, string>;
  languages?: Record<string, number>; sources_by_class?: Record<string, number>; us_share_of_items_30d?: number | null;
}
export interface MarketEvent {
  id: number; stage: string; status: ProcStatus; title: string; title_en: string | null; language: string | null; buyer_iso2: string | null; supplier: string | null; supplier_id: number | null;
  amount: number | null; currency: string | null; currency_ambiguous: boolean; amount_text: string | null; announced_at: string; deadline_at: string | null; url: string | null;
  has_official_evidence: boolean; evidence_count: number; indicative?: { amount: number; currency: string; rate_date: string; source: string } | null;
}
export const marketApi = {
  overview: (s?: AbortSignal) => get<MarketOverview>('/api/market/overview', s),
  coverage: (s?: AbortSignal) => get<Coverage>('/api/coverage', s),
  country: (iso2: string, s?: AbortSignal) => get<MarketCountry>(`/api/market/countries/${iso2}`, s),
  events: (p: { country?: string; status?: string; stage?: string; to?: string; limit?: number; offset?: number }, s?: AbortSignal) =>
    get<{ total: number; events: MarketEvent[] }>(`/api/market/events${qs(p)}`, s),
};
