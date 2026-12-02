# Architecture

```
 RSS/Atom feeds (33 sources, 34 feeds)                       Browser (desktop / tablet / phone)
        │  httpx · robots.txt · ETag/Last-Modified ·                │  React 19 + Three.js / R3F globe
        │  backoff · per-host rate limit · isolation                │  Tailwind · Framer Motion · Lucide
        ▼                                                           ▼
 ┌───────────── worker (launchd, nice 10) ─────────────┐   ┌──────── api (launchd, :8880) ────────┐
 │ ingest → normalize → dedupe → store                 │   │ FastAPI: read API · admin API (token) │
 │ classify (deterministic rules, provenance)          │   │ TTL cache · rate limit · CSP headers  │
 │ AI pass (Ollama, bounded batch, validated)          │   │ serves web/dist (SPA)                 │
 │ 06:00 ET briefing · 05:30 full refresh · 03:30 backup│   └───────────────────┬──────────────────┘
 └──────────────────────────┬──────────────────────────┘                       │
                            ▼                                                   ▼
              PostgreSQL 17 (dedicated cluster, Unix socket only, 64 MB shared_buffers)
```

## Frontend (`web/`)

* **Globe** (`src/globe/`). A real Three.js sphere. Country identity comes from an **equirectangular ID raster** built at build time
  from Natural Earth 1:50m (`scripts/build-geo.mjs`, exact even-odd scanline fill, antimeridian-safe, with a sanity check that fails the
  build on fill errors). The fragment shader samples it to color each pixel by that country's news state (a 256×1 data texture), and
  picking is an O(1) lookup of the same raster at the hit point, so the colors and the picking always agree.
  Borders are 1:50m line segments (1:110m on low-power devices); hover and selection outlines are thick Line2 geometry.
  Lighting: the real sub-solar point at load time (terminator and night side), fresnel rim, back-face atmosphere halo, sparse stars.
* **Interaction.** OrbitControls with damping, zoom limits 1.42–6.5 globe radii, and immediate idle rotation that pauses on hover or selection and
  resumes 4.5 s after the last interaction. Click (a drag over 6 px is not a click) centers the country by slerping the camera. Double-clicking
  empty space resets the view; clicking empty space clears the selection. Keyboard: arrow keys rotate, +/- zoom, Esc clears. Touch: drag, pinch, tap.
  `camera.setViewOffset` keeps the globe centered between the side panels, or above the bottom sheet on phones.
* **Performance.** `frameloop="never"` while the tab is hidden; adaptive DPR (PerformanceMonitor); 4096 or 2048 ID map by device class;
  prefers-reduced-motion disables rotation, pulsing and transitions. Measured: 61 fps on the M4, 56 MB JS heap.
* **Fallback.** No WebGL (or `?nogl`): a 2D Natural Earth SVG map with the same colors and selection.
* **Panels.** A live feed refreshed every 5 minutes, a legend with a recency/volume toggle and the actual last-ingest time, and a country panel with five
  domain tiles (counts), date/source/sort filters, 3 stories then incremental "More News" (10 per page), empty and offline states,
  the briefing (history, print/PDF), search (full text + facets + date presets), and source health.
* **Honesty rules in the UI.** Nothing is ever substituted when data is missing; panels say "unavailable" or "no reporting". AI summaries
  and publisher excerpts are labelled, and official sources carry an *Official* badge.

## Backend (`backend/gdi/`)

| Module | Role |
|---|---|
| `ingest/fetch.py` | HTTP with timeouts, 3 attempts, exponential backoff + jitter on 408/425/5xx/timeouts, never on 401/403/429; robots.txt cache (RFC 9309); per-host spacing; 8 MB cap; conditional GET |
| `ingest/normalize.py` | canonical URLs (https, no www, no tracking params), HTML/boilerplate stripping, title keys, UTC dates (future/missing dates → first-seen time, flagged `published_estimated`), feed images (https only) |
| `ingest/runner.py` | bounded thread pool; **one transaction per feed** (a bad feed cannot affect others); unique canonical URL + (source, guid); cross-feed syndicated copies linked via `duplicate_of`; relevance filter for general-interest sources; per-feed health |
| `classify/gazetteer.py` | country detection: names, demonyms, capitals, institutions; longest-match spans; negative contexts (New Mexico, Indian Ocean, Latin America…); ambiguous names (Georgia, Jordan, Chad, Santiago…) need corroboration |
| `classify/lexicon.py` | weighted domain lexicons (incl. **Cyber & AI**: cyber, AI/ML, software, autonomy, C2/JADC2, data, EW, quantum), article types, defense-relevance signal, ~300 entities (contractors, agencies, services, programs, platforms, technologies, contract vehicles) |
| `classify/rules.py` | deterministic classification: primary vs mentioned countries, scope (national / multinational / regional / global), up to 3 domains, type, entities, **transparent relevance** (weighted components stored in `relevance_basis`), confidence, `uncertain` when evidence is insufficient |
| `classify/ai.py` | Ollama/Claude calls. Article text is sent as a JSON string field and the prompt states that it is untrusted data. Output must be strict JSON and is rejected if it adds numbers or names not in the source, echoes instruction-like text, contains URLs, or falls outside length bounds. |
| `classify/pipeline.py` | applies the rules, stores provenance (`classifier_version`, `classified_at`, method per country/domain); AI pass in bounded batches, never repeated for unchanged input (`ai_input_hash`), every call logged in `ai_runs` |
| `briefing/generate.py` | the daily briefing (below) |
| `api/main.py` | REST API, admin API, static app |
| `worker.py` | the scheduler, single instance via a Postgres advisory lock |

### Daily briefing (format v2, `briefing/v2.py`)

1. **Window.** The 24 h before generation (06:00 America/New_York), extended in 24 h steps to at most 72 h if fewer than 15 classified stories exist.
2. **Developments.** Related stories are clustered: they share a salient entity and primary country, or have a headline token overlap of at least 0.4.
   A development cites up to six reports. Ranking combines the best relevance score with corroboration by several sources.
3. **Synthesis and translation.** Each selected development gets an English title and a 2–3 sentence summary written from its reports
   (Claude if a key is configured, else local Ollama). Non-English reporting is translated, and the original headlines are kept (`originals`).
   Validation: no number or name absent from the cited text. Title Case words in headlines are checked against the system dictionary,
   and a country named in a title must appear in the cited reporting. If validation fails, the entry falls back to the publisher's own words
   with attribution ("Also reported by …"). An untranslated item keeps its original headline with a "translation unavailable" note.
4. **Sections.** (1) Executive summary: 5–10 developments, at most 2 per country. (2) Regional intelligence (6 regions). (3) Air, Land, Sea,
   Space and Cyber & AI. (4) Contracts and procurement (a development is *Confirmed* when a headline states an order, award or signature),
   plus industry and budgets. (5) Strategic implications, emerging trends (each trend must connect at least 2 developments), and inferred
   procurement signals.
5. **Labels.** *Reported* or *Confirmed* (facts from the cited reports), *Analysis* (interpretation, limited to cited facts), and *Inferred*
   (possible, not announced). Analysis cites developments, which map back to article citations.
6. **Storage, failure, and output.** Stored per date with a citations table; a failed run never replaces an existing briefing (stale flag + reason).
   Viewable in the app, or as a print/PDF layout at `GET /api/briefings/{date}/print`. Briefings in the earlier v1 format still render.
   Measured: about 5 min on qwen3.5:9b for ~35 developments (one model call each, run at 06:00).

## Knowledge graph, timeline, connected navigation (Phase 3)

See `docs/PHASE3_REPORT.md`. Module `backend/gdi/kg/`: `reference.py` (curated canonical names, aliases, HQ, parents), `extract.py` (pure: normalisation,
alias matching, suffix-based discovery, positional relationship/contract rules), `store.py` (persistence, merging, evidence aggregation, HQ fallback,
`country_day_stats`, `rebuild()`). API in `backend/gdi/api/intel.py`. UI: `Timeline.tsx`, `EntityProfile.tsx`, `GraphExplorer.tsx`, organisation strip and
entity chips in `CountryPanel.tsx`. Worker: KG step after classification in every ingest cycle; `reprocess` job daily at 04:30 ET.

## Ask GDI (Phase 4)

See `docs/PHASE4_REPORT.md`. Pipeline (`backend/gdi/ask/`), retrieval first, the model last:
1. `answer.validate_question` — length, printable text, refusal of instruction-override / configuration questions.
2. `scope.parse` — deterministic, no model: countries (gazetteer), regions, domains, entities (alias index), reporting period, intents
   (compare / contracts / trend / technology), keywords, unknown capitalised terms, follow-up inheritance and narrowing (`anchor`).
3. `retrieve.retrieve` — PostgreSQL only (full-text + structured filters, `statement_timeout`): up to 12 articles (with licensed full text where stored),
   10 contracts (official USAspending awards and reported contracts), 10 typed relationships (confidence ≥ 0.6), computed statistics. Scope
   dimensions combine with AND; when fewer than 3 articles match, one constraint at a time is relaxed and the relaxation is reported as a gap.
4. `answer.gaps_and_sufficiency` — unknown terms, relaxed constraints, award-data lag, thin evidence; no substantive evidence → explicit
   "Insufficient evidence" answer without calling the model.
5. Model (Ollama, one at a time under a lock with a queue timeout; Claude only if a key is configured, under a daily cap) receives the
   evidence as JSON data, with a system prompt that treats it as untrusted and requires a JSON answer with `S#` citations and a basis label.
6. `answer.validate_answer` — two layers. Lexical: statements need existing citations; numbers and names must occur in the cited text; amounts
   match a cited amount to the precision written; injection phrases and findings that start with a pronoun are dropped. Claim support
   (`ask/support.py`, `Checker`): ONE cited item must support the whole statement — recipient/giver, customer/agency, item/program, country roles,
   amount **and currency**, date, relationship kind (award / supply / develop / partner), direction, status (completed events such as
   "has delivered" need the source to say so; plans, proposals and "set to" stay anticipated); organisations that merely co-occur are
   not a relationship. The evidence label (confirmed / reported / anticipated) comes from the supporting item. Analysis lines may not assert
   awards, amounts, dates or typed relationships, and claims about change over time must cite a computed statistic.
   Anything that fails is removed; nothing surviving → the strongest evidence verbatim (`answered_extractive`).
   Truncated or invalid model output (`done_reason=length`, parse failure) gets exactly ONE retry with a shorter-output instruction; if the
   result is still cut off, what is complete and validated is shown with an explicit "may be partial" gap and is never cached.
   Prompt `ask-2.x`: 2–4 one-fact findings, no model summary (built from the two top validated findings), `num_predict` 600, `num_ctx` 4096
   (same as the classifier, so the shared Ollama model is not reloaded), evidence capped at ~3.8k characters, country-balanced for comparisons,
   generic search words ignored when specific ones match (`focus_items`).
   Answers are cached 30 min (64 entries) keyed on normalised question + effective scope + newest article/contract id + prompt version;
   degraded and incomplete answers are never cached. Per-stage timings are stored in `meta.timings`.
7. Audit: every run is stored in `ask_runs` (question, scope, retrieval timings and counts, source ids, provider/model, tokens, ms, outcome,
   validation report, answer) with a hashed client address.

Enrichment (permitted channels only): `enrich/usaspending.py` (official DoD awards via the public USAspending API), `enrich/govuk.py` (UK MoD
full text via the GOV.UK Content API, Open Government Licence). `kg/awards.py` turns awards into confirmed contracts and relationships.
UI: `web/src/components/AskPanel.tsx` (left-side panel; the live feed and legend yield their space and the globe re-centres).

## Global market intelligence (Phase 5A, `backend/gdi/market/`)

* **Evidence ladder** (`status.py`): confirmed (official record) > announced (official/company intent) > reported (media) > anticipated (tender/budget/plan) > signal
  (analytic). `confirmed` needs at least one official evidence row: enforced in code, by a deferred constraint trigger in PostgreSQL (also blocks deleting the last
  official evidence of a confirmed event), and by a nightly-capable audit (`GET /api/market/audit`). Company statements alone top out at `announced`; tenders and budgets
  at `anticipated`. Every change is written to `procurement_status_history`.
* **Currencies** (`currency.py`): original amount and currency are always kept. `$`, `¥`, `kr`, `Rs`, "dollars", "francs", "kroner" resolve only from an explicit qualifier
  (US$, A$, "Australian dollars") or a buyer-country hint; otherwise currency is NULL and `currency_ambiguous` is set. Language-dependent magnitudes (billion/billón/Billion)
  and ambiguous digit grouping leave the amount unset. `fx.py` loads ECB reference rates (daily) and returns a labelled *indicative* conversion only when both rates exist
  within 7 days of the record date; ambiguous or unconverted amounts are never converted.
* **Language** (`lang.py`): script + stop-word detection, no dependency; source language is preserved, English text is only ever additional.
* **Events** (`events.py`): the Phase 3 `contracts` rows are mirrored into events (idempotent `sync_events`, called each ingest cycle); a media-sourced row can never be
  `confirmed` regardless of its stored status. Ask GDI still reads `contracts` until phase 5E.
* **Watchlists and alerts** (`watch.py`, `api/market.py`): items are country, contractor/programme (children and merged duplicates included), keyword, technology, domain,
  region. Each list has one alert rule (triggers new / status_up / deadline_near, minimum evidence level). Evaluation runs after each ingest cycle, is incremental via
  cursors, starts from "now" (no historical flood), de-duplicates with a unique key and caps at 200 new alerts per run without losing the rest. Reads are open; writes need
  `GDI_WORKSPACE_TOKEN` (404 when unset, 401 when wrong). Delivery is the in-app inbox and a read-only Atom feed; nothing leaves the machine.

### International procurement feeds (Phase 5B, `market/feeds/`)

`ted.py` (EU), `ocds.py` (UK Find a Tender, AusTender), `sipri.py` (military expenditure, stdlib xlsx parser), orchestrated by `feeds.run_all` inside the worker's market
step (6 h minimum interval per feed; SIPRI weekly; settings keys `market.feeds.*`). `defence.py` decides defence relevance (buyer / CPV, with civil-buyer exclusions) and the
basis is stored on the event; `events.upsert_event` caps status at what the evidence class supports and only raises it by attaching evidence. New tables/columns: `budget_figures`,
`sources.licence/attribution`, `procurement_events.buyer_name/supplier_name/external_id/defence_basis`. Read API: `/api/market/overview`, `/api/market/countries/{iso2}`.

### Source coverage and freshness (Phase 5C-1, `api/coverage.py`)

Derived on request (cached 5 min) from `sources`, `source_feeds`, `procurement_events` and `budget_figures`; no new table or background job. Per-source state:
`fresh` (newest item within 14 days; statistics within 45), `quiet` (feed answers but nothing new), `degraded`/`failing` (consecutive failures), `unknown` (never succeeded) and `link-only`
(never fetched). A country is covered by sources that speak for it (`home_iso2`) or buy for it (procurement buyer country); statistics (SIPRI) and link-only sources do not count.
`GET /api/coverage` gives totals by state/region/country and the U.S. share of automated sources; `GET /api/market/countries/{iso2}` adds `source_coverage`.

### Watchlist authorization (`api/trust.py`)

`workspace` dependency: Bearer workspace token, or a signed `gdi_trust` cookie that is also backed by a per-request private-path check (Tailscale identity header on an allow-list,
no Funnel header, connecting process is Tailscale's proxy). Revocation: per-cookie deny-list (`settings: trust.revoked`) and a global epoch (`trust.epoch`). See docs/WATCH_AUTH.md.

## Database (Alembic migrations in `backend/migrations/`)

`regions`, `countries` (ISO 3166-1 alpha-2 PK; user-assigned XK/XN/XS for Natural Earth disputed areas), `sources`, `source_feeds`
(ETag, health, failures), `ingestion_runs`, `ingestion_errors`, `articles` (canonical record, feed excerpt, provenance, classification, AI summary
and model, generated weighted `tsvector` + GIN index), `article_countries` (role, score, method), `article_domains` (score, method),
`entities`, `article_entities`, `ai_runs` (model, prompt version, outcome, tokens), `briefings` (JSONB sections), `briefing_citations`,
`settings`, `job_runs` (operational log with duration and peak RSS), `procurement_awards` (official award records), `article_texts`
(licensed full text with licence and method), `ask_runs` (Ask GDI audit).
Phase 5A adds `procurement_events` (one row per procurement-lifecycle fact: stage, evidence status, buyer/supplier countries and entities, original-language title,
original amount and currency, `currency_ambiguous`), `procurement_evidence` (class government/intergovernmental/regulator/statistics = official; company; media; analysis),
`procurement_status_history`, `fx_rates` (ECB), `watchlists`, `watch_items`, `alert_rules` (incremental cursors), `alerts` (unique dedupe key).

## API

Public, read-only: `GET /api/health`, `/api/globe/status?mode=recency|volume`, `/api/stats`, `/api/news/latest`,
`/api/countries/{iso2}/summary`, `/api/countries/{iso2}/articles?domain&offset&limit&since&until&source_id&sort`, `/api/articles/{id}`,
`/api/search?q&domain&region&country&source_id&since&until&sort&offset&limit`, `/api/sources`, `/api/briefings`, `/api/briefings/latest`,
`/api/briefings/{date}`, `/api/briefings/{date}/print`.
Market (5A): `GET /api/watch/status|lists|alerts|lists/{id}/preview|feed.atom`, `GET /api/market/events[?country&entity&status&stage&q&to=EUR]`,
`GET /api/market/events/{id}` (evidence + history), `GET /api/market/audit`; workspace-token writes: `POST|PUT|DELETE /api/watch/lists`, `POST /api/watch/alerts/state`,
`POST /api/watch/evaluate`, `GET /api/watch/auth` (write rate limit 30/min).
Ask GDI: `POST /api/ask` {question, context} (rate limit 8/min, burst 4), `GET /api/ask/suggestions`, `GET /api/ask/runs/{id}`,
`GET /api/ask/runs/{id}/report` (printable research report; browser "Save as PDF").
Admin (bearer `GDI_ADMIN_TOKEN`; returns 404 when no token is configured): `GET /api/admin/status`, `POST /api/admin/ingest?full=`,
`POST /api/admin/briefings/regenerate`.
Validation via FastAPI/Pydantic (422), consistent `{"detail": …}` errors with no stack traces or paths, a 60 s cache on globe/stats/latest,
per-IP token buckets (ask 8/min, search 40/min, admin 20/min, other 300/min; `X-Forwarded-For` is trusted only from the local proxy, right-most entry), CSP / nosniff / no-referrer / frame-deny headers.

## Integration readiness (not wired, by design)

* **GeoFusion AI.** `GET /api/globe/status` and `/api/search?country=` give per-country, dated, sourced items that could be drawn as an overlay layer.
  GDI does not duplicate GeoFusion's aviation or maritime tracking.
* **GovCon Pipeline Agent.** Confirmed procurement items are queryable today (`article_type in (contract_award, procurement)`, entities
  `contract_vehicle`). Inferred signals live only in briefings and are labelled; nothing creates opportunities automatically.
* **AI Universe.** A standalone service on its own port with the same dark/violet language. A suite link or SSO would be added later through
  the gateway, with your approval. The production homepage was not touched.

### Discovery channels and yield (Phase 5C-2a)
`ingest/htmlkit.py` (stdlib HTML parser + CSS-selector subset, scripts/comments dropped), `ingest/channels.py` (sitemap, announcement-list and feed-autodiscovery parsing; pure functions over fetched bytes), `ingest/probe.py` + `ingest/discover.py` (probes, retry queue, `source_probes`), `ingest/listing.py` (turns sitemap/list pages into entries for the normal article store: title, link, date, snippet only; sitemap pages without titles get at most 10 head-metadata fetches per source per cycle). The ingestion runner now accepts `rss`, `sitemap` and `html-list` sources through one path (same Fetcher: robots.txt, per-host interval, size cap, conditional GET, per-source `cadence_h`). `/api/coverage` adds per-source yield (items/day, kept/stored, median fetch lag, robots state), languages, sources by class and the U.S. share of recent items; `/api/coverage/probes` lists the latest probe per candidate.

### Language gate and provenance (Phase 5C-2d)
`ingest/lang_gate.py` (wave-2 activation setting with audit evidence), `market/lang.py` (wave lists, detector), `models.ArticleProvenance` / table `article_provenance` (written in the same transaction as each new article by `ingest/runner.store_entries`, backfilled for older articles by migration `a4d6e8f0b203`). Coverage reports gated sources as `inactive`, and regional press per country separately from official sources (`press_by_country`).

### Translation and verified extraction (Phase 5C-2e)
`translate.py` makes lazy English machine translations with the local model only (tables `document_translations`; the original is never changed and the UI/API label it "machine translation"). Bounded to 20 items per worker cycle, only for visible articles in an active language (wave 1, or wave 2 after `lang_gate.activate`), and it yields to Ask GDI: it stops when an `ask_runs` row is under 90 s old (the worker and API are separate processes, so the Ask semaphore is not shared). Output is validated: every number must occur in the original, no new URLs, bounded length; rejected output is not stored. `extract.py` extracts amounts, dates (multilingual month names) and identifiers by rules, and optionally lets the model *propose* parties/amounts/identifiers; a proposal survives only if found verbatim (NFKC, case-folded) in the original text, amounts are always re-parsed by the rules, and failed proposals are kept as `rejected`. `/api/articles/{id}` returns `original`, `translation` (labelled, with a `stale` flag), `provenance` and `facts` (each with a span in the original).

### Relevance v2, soft reclassification and lifecycle links (Phase 5C-2f)
`relevance2.py` scores an item 0..1 in layers: multilingual capability lexicon (the things), institutional lexicon (the actors, counted once), civil/ceremonial negatives, a small registry source prior, KG entity count, and, only for the uncertain band (0.38-0.62), a local-model tiebreak with a strict JSON answer. `RULE_VERSION` is stored with decisions. Ingestion keeps a general-source item when the old English signal OR relevance v2 accepts it, so non-English press is no longer dropped by an English-only filter. For procurement events `defence_basis`, `defence_score` and `defence_rule_version` are stored; `market.feeds.reclassify(s, dry_run=True)` reports first, and a real run never deletes: an event that no longer qualifies gets `relevance_state='excluded'` with a row in `procurement_relevance_history` (and is re-activated if it qualifies again); lists, counts, coverage and alerts read only `active` events, direct links to an event still work.
`market/links.py` links events only through an identifier the publisher supplied (`procedure_ref`: TED procedure-identifier, OCDS ocid, PNCP compra number, SECOP process, AusTender contract number without the `-A<n>` amendment suffix). The database enforces it: a verified link must carry an identifier value and `possible_link` rows are unverified by constraint. Possible links (same buyer, similar title, within 400 days, no shared identifier) are suggestions only and never change status, evidence or counts. `/api/market/events/{id}` returns `links.lifecycle` and `links.possible_links`; `/api/coverage/pipeline` reports translation progress, relevance states, link counts and the evaluation caveats.
