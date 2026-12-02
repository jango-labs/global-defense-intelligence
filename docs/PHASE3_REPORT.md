# Phase 3 — Connected defense intelligence (2026-11-13)

**Preview:** http://127.0.0.1:8880 · tailnet: https://your-mac.your-tailnet.ts.net:8880/ (a tailnet-only Serve route added by the owner)
**Commits:** `02a6b4c` (baseline fixes + knowledge graph) → `6f5d008` (timeline, profiles, graph, navigation, quality jobs) → final commit (see `git log`)

## 1. Baseline verification (actual findings, before new features)

| Area | Finding |
|---|---|
| Ingestion | 9 runs in 24 h, 0 failed jobs; the last five runs added 68 articles, matching the database growth (622 → 690). The inflated 24 h "new" total came from runs before the 2026-11-12 RETURNING fix. Intermittent `robots` refusals (Naval News 503s) are handled per RFC 9309 and recover. |
| Deduplication | 0 duplicate canonical URLs; 10 syndicated copies linked; 1 duplicate title key in two different contexts (acceptable). |
| Dates | 0 estimated, 0 future dates. |
| Briefings | 2 stored, citation integrity 0 orphans. |
| Tests | 61/61 backend, 65/65 browser passing at start. |
| **Critical defect found** | The bare token **"US"** was never in the US alias list, so "US Army", "US and UK" etc. never produced a U.S. country attribution. Fixed, with an all-caps guard ("LET US KNOW"). |
| Other quality defects | Missing service aliases (Ejército de Tierra, SAAF); 127 articles without a country, 195 without a domain. After fixes + HQ fallback + reprocessing: 116 → now resolved per the counts below. |

## 2. Knowledge graph (PostgreSQL)

**Database changes** (Alembic `5e48e83ecb4a`): `entities` gains `origin`, `confidence`, `hq_iso2`, `hq_basis`, `parent_id`, `status`, `merged_into_id`, cached `article_count`, `first_seen`, `last_seen`;
new `entity_aliases` (unique normalised alias → one entity), `relationships` (typed edge between entity/country nodes: status, confidence, verification, evidence & source counts, first/last seen),
`relationship_evidence` (article, source, supporting sentence, rule, status, confidence, observed_at), `contracts` (award/procurement, contractor, customer entity or country, item, status, value as stated + parsed amount/currency, sentence),
`country_day_stats` (cached timeline aggregate); `articles.kg_version` for incremental processing.

**How relationships are made — and not made**
* Only explicit sentence-level statements in headlines/feed excerpts create relationships, via positional rules: recipient of an award verb, the subject of "wins/has been awarded", "contract … with X", customer countries only in customer positions ("Belgium has awarded", "Danish order", "order from …"), a country as the subject of a procurement verb, a direct "X develops/builds Y", explicit partnership wording with exactly two organisations (never inside a name like "United Launch Alliance", never in a competition context).
* **Status:** *confirmed* = announced by an official government source; *reported* = journalism states it happened; *anticipated* = expected/planned/competing. **Verification:** official / corroborated (≥2 independent sources) / single-source / reference.
* **Co-mentions are never stored as relationships.** They are computed on demand and labelled "co-mentioned in N articles".
* Headquarters and parent companies come from a curated reference list and are labelled "reference" with that provenance; they are never presented as article findings. HQ is used as an article's country only when the article names no country and exactly one HQ applies (26 articles).
* New organisations are discovered only from explicit corporate suffixes (Inc., Ltd, GmbH, AG, plc…), never from Title Case headlines (15 discovered, e.g. Cochin Shipyard, LeoLabs, Neros).
* Alias normalisation folds case, accents, punctuation and legal suffixes (Lockheed Martin Corporation = Lockheed Martin; The Boeing Company = Boeing; Saab AB = Saab) but keeps distinct organisations apart (General Dynamics ≠ General Atomics, Leonardo ≠ Leonardo DRS, Raytheon ≠ RTX — linked by `part_of`). Ambiguous aliases were removed (bare "Ministry of Defence", "Typhoon", "Bell", "Archer", "EDF", "OSC").
* An audit of the first extraction pass found 7 wrong relationships (e.g. "Anduril contracted by U.S. Army" when Safe Pro Group was the recipient; "AeroVironment supplies US" from "Virginia-based"; "ULA partners with SpaceX" in a sentence about competition). All were eliminated by the positional rules and are now regression tests.

**Current graph (live data):** 314 active entities (15 auto-discovered), 575 aliases, 12 legacy duplicates merged, 18 article-derived relationships with 20 evidence sentences + 129 reference relationships (HQ/parent), 16 contract/procurement records (all *reported*; official DoD contract digests carry no award text in their feed), 341 articles linked to entities.
The graph is intentionally sparse: feed excerpts are one or two sentences, and nothing is inferred beyond what they state.

## 3. Historical timeline
Compact control under the globe: Live · 7D · 30D · 90D · custom range · play/pause · scrubber over a daily-activity sparkline · 0.5–4× speed.
Frames use stored publication dates via the cached `country_day_stats` (one request per range; playback needs none). A frame = the 7 days ending at the playhead ("new" = that day).
Clicking a country during playback opens that period's summary and articles (since/until), with a visible period note; empty periods show an empty state. History begins 2026-09-23 (oldest feed item).

## 4–5. Contractor intelligence & connected navigation
Profiles for any entity (contractor, programme, platform, agency, service): aliases, HQ (verified/reference), parent/units, relationships grouped with evidence on demand, contracts split into confirmed / reported / anticipated with the stated value and source sentence,
related countries split into **customers/supply relationships** vs **appears in coverage of** (mentions), co-mentioned programmes/platforms/organisations (labelled), weekly activity, recent news with paging, "Geographic activity on globe" (countries coloured by articles naming the entity) and "Explore connections".
Navigation: Country → Domain → Article → (entity chip) Contractor → Programme → Related countries (globe) and Contractor → Programmes → Articles → Geographic activity; country panel "Organisations in X's coverage"; search lists matching organisations; Graph button in the header; Back stack in overlays.

## 6. Data quality & performance
Entity de-duplication and alias resolution (unique normalised aliases; merges audited), provenance on every edge, confidence threshold 0.6 for display (lower kept, hidden; adjustable in the explorer), daily 04:30 ET re-processing of uncertain items (first run: 106 → 104 uncertain, +8 domains via AI fallback), incremental KG processing in each ingest cycle (`kg_version`), cached aggregates (`country_day_stats`, `entities.article_count`), indexes on all edge endpoints and evidence/contract lookups.
`gdi.kg.store.rebuild()` reproduces the whole graph from stored articles in ~2 s.

## New API endpoints
`GET /api/timeline?since&until` · `GET /api/entities?q&kind&limit` · `GET /api/entities/{id}` · `GET /api/entities/{id}/articles` · `GET /api/entities/{id}/geo` ·
`GET /api/graph?entity|country&comentions&min_confidence` · `GET /api/relationships/{id}` · `GET /api/countries/{iso2}/summary?since&until` (historical) · article objects now include `entities`.

## 7. Validation
* **Backend:** 100/100 passed (61 existing + 39 new: alias normalisation, wrong-merge prevention, ambiguous words, discovery, every extraction rule incl. the audited false positives, injection text, provenance & corroboration, official→confirmed, no relationship from co-mention, idempotent reprocessing & stale-evidence removal, profile accuracy, empty states/404, graph labelling & evidence, cross-navigation, timeline vs stored records, period-bound history, query performance < 400 ms).
* **Browser (`scripts/e2e.mjs`, Chromium on the M4 GPU):** 84/84 passed — the 65 existing checks (globe, panels, search, briefing, tablet, phone, fallback) plus timeline colouring = stored counts (71/71), scrubbing, play/pause, historical country panel, empty period, back to live, country → organisation → profile → graph → back → country, article → contractor, typed vs co-mention edges, edge evidence, profile sections/status labels/evidence, geographic activity, organisation search; no panel overlap, axe clean, 61 fps.
* **Screenshots:** `docs/screenshots/phase3/1-historical-timeline.png`, `2-contractor-profile.png`, `3-knowledge-graph-explorer.png`, `4-country-to-contractor.png`; regression set in `docs/screenshots/refined/`.

## Resource usage
API ~96 MB, worker ~72 MB, PostgreSQL ~3 MB postmaster (+ backends; 64 MB shared buffers); database 18 MB. KG full rebuild ~2 s CPU; nightly reprocess ~110 s (mostly the bounded AI pass). Live latencies: globe status 4 ms, timeline (90 days) 17 ms, profile 27 ms, graph 16–103 ms, search 18 ms.
No new services or dependencies; no graph database (PostgreSQL queries are well under 0.2 s at this scale).

## Known limitations
* Sparse relationships by design: only explicit statements in short feed excerpts; full article text is not stored (licensing). Official DoD contract digests list no awards in their feed text, so no *confirmed* contracts exist yet.
* Contract values are kept as stated; amounts are parsed only when currency and number are explicit; no currency conversion.
* Rule-based extraction is English-centric (Spanish handled for countries/domains, not relationships).
* HQ/parent facts come from a curated reference list (≈115 companies); others show "HQ: not verified".
* Timeline history starts at the first ingested item (2026-09-23); it reflects GDI's coverage, not all global reporting.
* Co-mentions can surface unrelated names that share an article; they are labelled and never treated as relationships.
