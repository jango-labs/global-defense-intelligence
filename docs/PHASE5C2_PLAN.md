# Phase 5C-2 plan: broader official discovery, regional press, multilingual evidence

Status: **proposal for review. Nothing here is implemented.** Builds on 5C-1 (`b259158`: ministry RSS feeds, coverage and freshness).
GDI is a global defence intelligence platform: no U.S. federal contracting assumptions (no FPDS/NAICS-style fields, no USD default, no prime/sub model); a U.S. source is one national source among many and the coverage meter reports the U.S. share.

## 1. Why 5C-1 yielded little, and what 5C-2 changes
Blind RSS discovery found 10 usable feeds out of about 80 candidate sites. Most defence sites have no feed, sit behind bot protection (403) or have robots.txt that cannot be fetched. 5C-2 adds three *permitted* channels and a systematic way to find them, and it does not circumvent anything.

## 2. Permitted discovery channels (every candidate is probed and recorded in `docs/SOURCES.md` before adoption)
| Channel | How | Guardrails |
|---|---|---|
| Documented APIs | national open-data and procurement APIs (OCDS/JSON, CKAN, SPARQL): e.g. Poland (BZP/ezamowienia), Norway (Doffin), Netherlands (TenderNed), Spain (PLACE), Italy (ANAC), Brazil (compras.gov.br / PNCP), Korea (G2B open API), Colombia/Chile/Mexico open contracting | published terms, key-less or public key only, per-API rate limit from the docs |
| Sitemaps | `sitemap.xml` / news sitemaps listed in robots.txt give new URLs without crawling | robots.txt (RFC 9309) and `Crawl-delay` honoured; only URLs listed; conditional GET |
| Announcement list pages | an allow-listed list page per site (e.g. "News", "Press releases") fetched with a declarative selector spec in YAML (item, link, date, title) | robots permits it; at most one list page and N article fetches per cycle; no login, no forms, no JS-rendered scraping, no paywall; stop on 403/429 and back off, never work around |
| Feed autodiscovery | `<link rel=alternate>` and well-known paths on the second pass (re-probe sites whose robots.txt was unreachable) | same as 5C-1 |

Registry additions (`sources.yaml`): `access: api|sitemap|html-list|rss|link-only`, `selectors`, `cadence`, `language`, `country`, `region`, `reliability_tier`, `licence`, `robots_checked_at`, `terms_url`.

## 3. Regional and multilingual publications
Add regional defence press and company newsrooms, headline + snippet + link only (P3), each with country/region and language. Priority gaps by region (from the coverage meter): Africa, Middle East, Central/South Asia, South-East Asia, Latin America, Eastern Europe. Language waves per P1: wave 1 (es, fr, de, pt, it, pl, tr) plus sv, no, fi, nl, ko, ja now; ru, uk, ar, zh, fa, hi, id, he after a labelled test set and native-speaker spot check. State-controlled outlets are included only with a visible "state media" flag, capped at `reported` (P2).

## 4. Evidence preservation and English translation
* Every item keeps `original_lang`, original title/excerpt, canonical URL, fetched_at, content hash, and a **provenance record** (source key, channel, HTTP status, robots state, licence). Nothing original is overwritten.
* `document_translations(doc_id, target_lang='en', text, model, source_hash, created_at)`: derived, regenerable, labelled "machine translation" in the UI.
* Local Ollama only (P4), lazily and only for items that pass relevance and are viewed or alerted; bounded queue (default 20/cycle), paused when Ollama is busy; the interactive Ask GDI path has priority.
* **Evidence-grounded extraction**: names, amounts, currencies, dates and programme identifiers are extracted by rules first, model second, and every extracted value must be found verbatim (after normalisation) in the original text; otherwise it is dropped. The model never supplies amounts, dates, parties or citations. English summaries cite the original sentence span.
* Status ladder unchanged: company announcement ≤ `announced`, trade press ≤ `reported`, only an official record can be `confirmed`.

## 5. Defence relevance and source reliability
* Relevance v2 (layered, auditable): hard rules (multilingual buyer/body lexicon, CPV/NATO codes, civil exclusions, source priors) → knowledge-graph entity and platform features → local-model tiebreak for the uncertain band only, with a strict JSON schema. Stored: `defence_basis`, `defence_score`, `defence_rule_version`; `reclassify` dry-run before any deletion.
* Evaluation set written separately from the rules: at least 400 items, at least 12 countries and 8 languages, one third held out. Targets: precision ≥ 0.90, recall ≥ 0.80 overall, no language/region below precision 0.80 (a failing slice is shown as `signal`, not hidden). The 5B CPV-only false positives are regression cases.
* Reliability tier per source (1 primary official record, 2 official announcement, 3 company, 4 trade/regional press), shown beside every item and never collapsed into one score. Corroboration count shown; press corroboration never promotes a status.

## 6. Procurement lifecycle linking
Link requirement → tender → award → contract → amendment only through official identifiers (TED/OCDS ocid, procedure ids, national contract numbers, framework/lot ids) or explicit related-notice references. Fuzzy "same buyer and similar title" pairs appear only as unverified `possible_link` suggestions and never change status or counts. Backfill TED/UK/AU history by identifier (SQL).

## 7. Coverage, freshness and yield metrics
Extend `/api/coverage`: per source new items/day, yield (relevant items / fetched), median lag to publication, last success, robots state; per country and region: adopted sources by class, fresh share, languages covered, U.S. share of sources and of items; a "balance report" per cycle. Country panel keeps the existing coverage chips and adds yield and language.

## 8. Resource plan (Mac Mini M4, shared)
Same worker loop; per-source cadence (ministries 2 h, press 3 h, APIs 6 h, sitemaps 6 h); global concurrency 2; per-host 1 req / 2 s; response cap 2 MB; ETag / Last-Modified; backoff and circuit breaker per source. Budgets verified by measurement and reported: worker RSS +≤100 MB, DB growth ≤20 MB/week, full cycle < 5 min, no new daemon or heavy dependency. Existing cinematic UI unchanged; additions live in existing panels.

## 9. Tests and acceptance criteria
* Connector tests from real trimmed fixtures (offline): API, sitemap, html-list (selector specs), robots enforcement (disallow, unreachable, Crawl-delay), 403/429 backoff without retry storms, partial-failure isolation, size caps, dedupe.
* Provenance: every item has original text, language, hash, channel and licence; translations regenerate from the original.
* Safety: instruction text in pages ignored (injection tests); extractions absent from the original are rejected; company/press never reach `confirmed` (property test); audit stays at 0 violations.
* Relevance and lifecycle metrics per section 5 and 6 on the held-out set; no auto-link without an identifier.
* Regression: backend suite, Ask suite (229/13/1), browser suite and a 50-source load simulation within section 8 budgets.
* Acceptance: at least 40 adopted sources in at least 30 countries across at least 5 regions with recorded probes (non-adoptions listed with reasons; if fewer are lawful the coverage meter says so); coverage and freshness shown for every source and country; U.S. share of sources below 25%; resource budgets met on live measurements.

## 10. Delivery (stop for review after each)
1. 5C-2a: registry extensions, probes (API, sitemap, html-list), robots retry queue, yield metrics.
2. 5C-2b: API and sitemap connectors for 8-10 national procurement/announcement sources.
3. 5C-2c: html-list connector with selector specs; first ministries and company newsrooms.
4. 5C-2d: regional/multilingual press, language detection, provenance records.
5. 5C-2e: translation and verified extraction.
6. 5C-2f: relevance v2 with the labelled set; lifecycle linking; balance report.

## 11. Decisions requested
* Q1: allow html-list scraping of permitted announcement pages (recommended, with the guardrails above) or restrict to APIs, sitemaps and feeds.
* Q2: wave-2b languages (ru, uk, ar, zh, fa, hi, id, he) after a labelled test set (recommended) or later.
* Q3: an evaluation labeller: you for a 100-item spot check (recommended) or model-assisted labels only.
