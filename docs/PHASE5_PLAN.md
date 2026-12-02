# Phase 5 plan — Global Defense Market Intelligence (for review; nothing here is implemented)

Status: **plan only**, written 2026-11-13 after inspecting the Phase 4 system (commit `fab4bdd`). No code, schema, source or service has been changed.

## 0. What Phase 5 adds, in one paragraph
GDI becomes a *market* intelligence tool for every defense market, not a reader of news about them. Users keep **watchlists** (countries, contractors, programs,
platforms, technologies, keywords); GDI ingests **international procurement signals** (tenders, programs, awards, budgets, investments, exports,
multinational partnerships) in their original language and currency; an **alert and digest** layer tells the user what changed; and **analytics** compare countries,
contractors and technologies over time. Every item carries an explicit evidence status — **confirmed / announced / reported / anticipated / signal** — that is
only ever raised by documentary evidence, never by inference. The globe stays the centre of the interface; everything new opens as panels and globe layers
in the style of the existing Ask GDI, country and entity panels.

## 1. What exists today (inspection findings that shape the plan)
| Area | Current state | Consequence for Phase 5 |
|---|---|---|
| Stack | FastAPI + PostgreSQL 29 MB + one launchd worker (single process, advisory lock, schedule: ingest every 3 h, briefing 06:00 ET, backup 03:30); React/Three globe; Ollama `qwen3.5:9b` (Claude optional); 4 Alembic migrations | Reuse all of it. No new service, queue or database. New work = new tables, new jobs in the same worker, new panels. |
| Content | 724 articles, 47 sources (32 RSS, 15 link-only, 1 API), 80 countries seen. **696 English, 28 Spanish.** 243 articles (34 %) come from sources flagged `us_centric`; the US alone is ~50 % of country attributions (US 357, GB 53, IN 51, AU 28, RU 26, UA 24, CN 24, TR 15 …) | The data is **globally thin and US-heavy**. Cross-country analytics would mostly measure source coverage, not market activity. Phase 5 must (a) add non-US sources and (b) show coverage alongside every comparison. |
| Procurement data | `contracts`: 1,103 confirmed (USAspending, all USD, U.S. DoD only), 16 reported (1 GBP, rest USD/none). `relationships`: 667 confirmed `contracted_by`, 32 `works_on`, a few reported `partners_with`/`supplies`/`procures`. Entities: 662 contractors, 62 platforms, 47 agencies, 43 programs, 16 technologies | The status ladder (`confirmed/reported/anticipated`) and evidence tables already exist and are respected by Ask GDI. Extend, don't replace. Today "confirmed" = U.S. official data only. |
| Language/currency | `articles.language` exists; classification lexicon is English + some Spanish; `kg/extract.py` parses `$ £ € ₹ Rs A$ C$ NZ$ USD EUR GBP` only (no ¥ ₩ ₺ zł kr R$ CHF …); values kept verbatim in `value_text`; no FX | Needs a currency registry, per-language term packs and a translation layer. Original text is never overwritten. |
| Ask GDI | Evidence-grounded, claim-checked (Phase 4: first-run blind-set rejection of false claims 68–87 %, true-claim acceptance 81–100 %; 13 documented gaps) | New data must flow through the same retrieval and claim checker; currency and status rules need explicit tests. |
| UI | Globe + header buttons (Briefing, Home, Ask GDI, Graph, Sources, Search), CountryPanel, EntityProfile, GraphExplorer, Timeline, evidence badges `.kgs`, no chart library (SVG by hand) | New features = new panels/globe layers using the same components and badges; no chart dependency needed. |
| Users/auth | None. Private tailnet, per-IP rate limits, admin bearer token for admin endpoints | Watchlists/alerts are *personal configuration*: needs a decision (§9, D1). |
| Ops | Mac mini M4 16 GB shared with other AI apps; worker RSS tracked per job; ingest ≈ 108 s avg; briefing ≈ 148 s | Hard budget for anything added (§7). |

## 2. Core design: one evidence model for everything
### 2.1 Status ladder (used by procurement events, relationships, alerts, digests, Ask)
| Status | Meaning | Allowed evidence |
|---|---|---|
| **confirmed** | The procurement fact is recorded by an official or primary record | Government award/contract notice or register, official gazette, tender-portal notice of award, regulator/stock-exchange filing, official MoD announcement stating the contract was signed/awarded |
| **announced** | An actor officially states a decision or plan but the procurement record is not yet seen | Government/MoD press statement of intent or approval, budget decision, company press release/investor-relations order announcement |
| **reported** | Credible media report, not matched to an official record | News articles (trade press, wire) |
| **anticipated** | An opportunity or plan not yet awarded | Published tender or prior-information notice, budget line, requirement/RFI, ministerial plan, forecast |
| **signal** | Analytic output, not a fact about the world | Statistics, trends, model-derived or rule-derived indicators, "may be relevant" matches |

Rules (enforced in code **and** by a database check plus a nightly audit test):
1. `confirmed` requires ≥ 1 evidence row whose `source_class` is in the official set. No evidence row → cannot be stored as confirmed.
2. Status moves **up** only when a new evidence row of the higher class is attached (the evidence is what promotes; a timestamped `status_history` row records old status, new status and the evidence id). It moves **sideways/down** (e.g. tender cancelled) the same way.
3. Inferred relationships (name-prefix parent links, AI/rule extraction, co-mention) can never be promoted by confidence score alone; they stay `inferred`/`reported`.
4. Analytic signals are labelled `signal` everywhere (badge, alert text, digest, Ask answers) and never appear in a "confirmed" count.
5. Currency conversions are *derived display values*, labelled "indicative", never stored over the original amount, and never used to decide status.

### 2.2 Lifecycle stage (orthogonal to status)
`budget` → `requirement` → `tender` → `award` → `contract` → `delivery` / `export` ; plus `investment` and `partnership` as non-linear kinds. A tender notice is stage `tender`, status `anticipated`; the later award notice is stage `award`, status `confirmed`, linked via `supersedes_id`/`programme`.

## 3. Database changes (one Alembic migration per sub-phase; all additive, nothing dropped, Phase 4 tables untouched)
| Table / change | Purpose | Key columns |
|---|---|---|
| `procurement_events` **(new)** | Unified record for tenders, programmes, awards, contracts, budgets, investments, exports, partnerships from any country | `kind`, `stage`, `status`, `buyer_iso2`, `buyer_entity_id`, `supplier_entity_id`, `supplier_iso2`, `item_entity_id` (program/platform), `technology_tags[]`, `title_original`, `title_en`, `language`, `description`, `amount_original`, `currency` (ISO 4217 or NULL), `currency_ambiguous`, `amount_text`, `quantity`, `procedure` (normalised: open/restricted/negotiated/direct/framework/G2G/FMS/…), `classification_codes` (CPV/NATO/other), `deadline_at`, `event_date`, `announced_at`, `source_id`, `url`, `licence`, `confidence`, `legacy_contract_id`, `supersedes_id`, `dedupe_key` (unique) |
| `procurement_evidence` **(new)** | Evidence rows (pattern of `relationship_evidence`) | `event_id`, `source_id`, `article_id` / `award_id` / `document_ref`, `sentence`, `source_class`, `is_official`, `language`, `retrieved_at` |
| `procurement_status_history` **(new)** | Audit of every status change with its evidence | `event_id`, `from_status`, `to_status`, `evidence_id`, `at`, `reason` |
| `budget_figures` **(new)** | Defense budgets and expenditure (analytics, comparisons) | `iso2`, `year`, `metric` (milit. expenditure / defense budget / procurement / %GDP), `value_original`, `currency`, `value_published_usd`, `basis` (constant/current), `source`, `vintage` |
| `arms_transfers` **(new)** | Exports/imports between countries (from open datasets) | `supplier_iso2`, `recipient_iso2`, `item_category`, `quantity`, `value_indicator`, `year`, `status` (delivered/ordered per source), `source` |
| `fx_rates` **(new)** | Daily reference rates for indicative conversion | `day`, `currency`, `per_eur`, `source` (no rate → no conversion shown) |
| `sources` (+cols) | Licence/attribution and access class | `licence`, `attribution`, `source_class` (tender-portal / official-gov / company-ir / trade-press / statistics), `access_method` (rss / api / bulk / link-only), `country_iso2` coverage |
| `articles` (+cols) | English rendering of non-English items; original untouched | `title_en`, `summary_en`, `translation_model`, `translated_at`, `translation_input_hash` |
| `watchlists`, `watch_items` **(new)** | What the user watches | list: `name`, `description`; item: `target_type` (country/entity/keyword/technology/domain/region), `target_ref`, `options` (statuses, min confidence, languages) |
| `alert_rules`, `alerts` **(new)** | Triggers and the inbox | rule: `watchlist_id`, `kinds[]`, `min_status`, `frequency` (instant-in-app/daily/weekly), `cursor`; alert: `rule_id`, `event_id`, `trigger` (new / status_up / amount_changed / deadline_near), `dedupe_key` unique, `state` (new/seen/dismissed) |
| `digests`, `digest_citations` **(new)** | Daily/weekly digests (pattern of `briefings`) | `watchlist_id`, `period`, `window_*`, `sections` JSONB, `generator`, `status`; citations to events/articles |
| `analytics_*` **(new, plain tables refreshed after each cycle like `country_day_stats`)** | Country/contractor/technology monthly aggregates | `iso2` or `entity_id` or `tag`, `month`, counts by `kind` and `status`, confirmed value (original currency kept; indicative USD only where a rate exists), `coverage_sources` (how many sources reported on that country that month) |
Backfill: the 1,119 existing `contracts` become `procurement_events` (with `legacy_contract_id`); Ask GDI keeps reading `contracts` until §6 Phase 5E moves it behind a compatibility view, so nothing in Phase 4 changes behaviour before it is tested.
Retention/size: events are small; estimate to be **measured in 5B**, with a hard ceiling (see §7). All new tables are covered by the existing nightly `pg_dump`.

## 4. Source coverage plan
General rules (unchanged from earlier phases): official feeds/APIs/open data first; robots.txt (RFC 9309) honoured; no paywall or access-control bypass; restricted sites stay `link-only`; licence and attribution stored per source and shown; each source goes through `scripts/probe_sources.py` (status, parse, freshness, robots, licence) before adoption; a source that fails probing is documented, not forced.
**All candidates below are leads to be verified in the probe step — none has been tested, and licences/terms are stated as expectations to confirm, not facts.**

| Wave | Category | Candidates (to verify) | Notes |
|---|---|---|---|
| 5A | Existing data | USAspending (already), GOV.UK Content API (already), 47 existing sources | Foundation only: model, backfill, UI. No new network sources. |
| 5B | **Official procurement notices (open data)** | EU TED (EU/EEA defence & security notices, CPV 35xxxxxx and MoD buyers), UK Find a Tender / Contracts Finder (OCDS), Australia AusTender, Canada CanadaBuys open data, other national portals that publish OCDS/bulk data (candidates to scout: Poland, Norway, Netherlands, Spain, Italy, Brazil, South Korea) | Buyer-based and code-based filters keep volume small; most are bulk/API → no scraping. Defense-specific filtering rules documented per portal. |
| 5B | **Statistics** | SIPRI Military Expenditure and Arms Transfers databases, NATO annual defence-expenditure tables, EDA defence data, ECB daily reference rates (FX) | Annual/periodic bulk files → weekly check, tiny load. Used for `budget_figures`, `arms_transfers`, `fx_rates`. |
| 5C | **Company investor-relations / order announcements** | Rheinmetall, Saab, BAE Systems, Leonardo, Thales, KNDS, Hanwha Aerospace, KAI, Embraer, HAL, Elbit, Kongsberg, Airbus Defence, Mitsubishi Heavy … (RSS/IR pages where permitted) | Status `announced` (company statement) unless matched to an official record. |
| 5C | **Official MoD/agency announcements in local languages** | France DGA/MinArm, Germany BMVg/BAAINBw, Poland Armament Agency, Turkey SSB, Korea DAPA/MND, Japan MOD/ATLA, India PIB/MoD, Brazil/Colombia/Chile MoDs, Gulf and African MoDs where feeds exist | Language packs (below) required first; link-only when no feed. |
| 5C | **Regional trade press** | Latin America, Middle East, Africa, Asia-Pacific outlets, in English or the local language | Diversifies away from US-centric coverage (currently 34 % of articles). |
| Ongoing | Link-only (cannot be fetched) | Janes, Shephard, Flight Global, Defense Post … stay link-only | Unchanged policy. |

**Multilingual handling**
* Detection: feed language where declared, else a lightweight stop-word/script detector (no new dependency).
* Original-language metadata is always kept (`title`, excerpt, `language`, source country, original URL); English summaries are **additional** fields (`title_en`, `summary_en`) with model, timestamp and input hash, shown with a "machine translation · original language" badge and a link to the original.
* Wave-1 languages: Spanish (exists), French, German, Portuguese, Italian, Polish, Turkish. Wave 2 (needs tokenisation care / more evidence): Korean, Japanese, Russian, Chinese, Arabic. Term packs live in YAML next to the lexicon (domains, relevance, procurement terms).
* Procurement terminology map (e.g. *appel d'offres / Ausschreibung / licitación / pregão / ihale / przetarg / gara d'appalto* → stage `tender`; *contract award notice / Zuschlag / adjudicación / attribution* → `award`; *LoI / MoU / framework agreement / G2G / FMS / DCS / offset* → partnership/export kinds). The map is data, reviewed per language, and covered by labelled tests.
* Translation uses the existing Ollama route with the Phase 4 `introduces_new_facts`/number-and-name validator (numbers, names and currencies must survive translation, else the item keeps its original language only); capped per cycle (§7) and yielding to Ask GDI.

**Currencies**
* Registry of ISO 4217 codes + symbols/abbreviations (€ £ ¥ ₩ ₹ ₺ zł kr R$ CHF A$ C$ NZ$ S$ AED SAR …). Ambiguous symbols (¥, kr, $ without country) are stored with `currency_ambiguous` and **not** converted.
* The original amount and currency are always stored and displayed first. Indicative conversion (EUR-based ECB rates at the event date) is shown only where a rate exists and is labelled "≈ indicative"; currencies without a published rate show the original only. No conversion ever feeds a status decision or an Ask answer without the label.

## 5. UI additions (globe stays the hero; same visual language)
1. **Header:** two new buttons beside Ask GDI — **Watch** (eye icon) and **Markets** (bar-chart icon); both open left-side glass panels exactly like Ask GDI (live feed/legend yield space, globe re-centres, mobile = full-height sheet). Menu on phones as today.
2. **Watch panel (tabs):** *Watchlists* (create/edit, add via search chips; country/contractor/program/technology/keyword), *Alerts* (inbox with status badges, "why this alert", open source, dismiss), *Digests* (daily/weekly list, print/PDF, Atom feed link).
3. **Markets panel (tabs):** *Procurement* (filter by kind/status/country/period/language; each row shows original title + English summary, status badge, stage, original-currency amount with indicative conversion), *Compare* (2–4 countries: events by kind/status, budget, exports, with a visible *coverage* meter and sample sizes), *Contractors* (activity timeline per company), *Technology* (trend lines per technology/platform), *History* (extends the existing timeline).
4. **Globe layers** (extend the existing mode switch): *Procurement activity* (events per country, status-filterable), *Budget* (expenditure/%GDP), *Exports/Imports* (supplier→recipient arcs for a selected country). Same shaders/legend system as the volume/recency modes.
5. **Existing panels:** CountryPanel gets a *Procurement* tab; EntityProfile gets a *Market activity* section and a **Watch** toggle; every country/entity/program/technology gets a Watch button. Timeline playback gains an events series.
6. **Status badges:** extend `.kgs` with *Announced* and *Signal* (colour-blind-safe pairs, text always present, axe-checked); a single legend explains the five statuses.
7. **Not changed:** globe rendering, briefing, graph, search, Ask panel layout, country/domain panels.

## 6. Phased implementation (each phase ships and is validated independently; Ask GDI and Phase 4 tests run at every phase)
| Phase | Scope | Exit criteria |
|---|---|---|
| **5A Foundations** (size M) | Migration 1: `procurement_events/evidence/status_history`, status rules + DB check, currency registry & parser, `fx_rates` (ECB), language detection, backfill 1,119 contracts; watchlists CRUD; alert rules + evaluation on existing data; in-app inbox; Watch panel v1 | All Phase 4 suites unchanged and green; status-invariant tests pass; currency parser ≥ 98 % exact on a 200-amount labelled set (incl. ambiguous cases → NULL, never guessed); backfill row counts reconcile with `contracts`; alerts replay test (fixtures → expected alerts, no duplicates, status-upgrade alert) |
| **5B International procurement + statistics** (size L) | Probe & adopt wave-1 official portals and statistics; per-portal defence filters; `budget_figures`, `arms_transfers`; Markets→Procurement tab; globe *Procurement activity* + *Budget* layers; Sources view shows licence/attribution | Each adopted source passes probe; ≥ 15 countries with confirmed official procurement records; measured volume/load within §7 budgets; 100 % of confirmed events have an official evidence row (audit query = 0 violations); non-US share of procurement events reported honestly |
| **5C Multilingual + company/MoD sources** (size L) | Language packs (fr/de/pt/it/pl/tr), procurement-term map, translation pass (capped, validated), IR and local-language MoD sources, regional trade press | Labelled set of ≥ 150 non-English items: stage/kind precision ≥ 90 %; **0** confirmed-status errors in a 100-event audit sample; translation validator preserves 100 % of numbers/names/currencies (failures keep original only); bilingual display verified in browser tests |
| **5D Digests & analytics** (size M) | Digest generator (deterministic selection → model narrative → claim-checked → deterministic fallback), daily/weekly schedule with catch-up, print + Atom feed; analytics tables; Compare/Contractors/Technology/History views; coverage meter | Every digest sentence cited and passes the claim checker; digest generation ≤ 3 min and skipped gracefully when Ollama is busy; analytics endpoints p95 < 300 ms from cache; comparisons below sample thresholds are suppressed/labelled; coverage meter shown on every comparison |
| **5E Ask GDI integration + hardening** (size M) | Ask retrieval over `procurement_events`, `budget_figures`, `arms_transfers` through a compatibility view; claim-checker rules for stage/status, buyer vs supplier, currency (no unlabelled conversion), original vs English text; security and performance pass | New untouched claim set (≥ 40 non-US/multi-currency claims) run once, FP/FN reported separately; live 12-question evaluation no worse than 15 % vs Phase 4 final (median/p95/fallback/completeness); full regression (backend, Ask, browser, security) green |

**Continuous claim-validation track (does not block features):** every sub-phase adds claims for the data it introduces to a *development* set and keeps one *untouched* set per phase (run once). Known gaps stay in the strict-xfail ledger (`tests_ask/test_claims.py`) so improvements and regressions are visible. Software tests are never presented as proof of analytical accuracy; each phase includes a human review of sampled live answers/digests.

## 7. Operational considerations (resource and safety budget)
* **No new services.** Same three launchd jobs; new work = new jobs in the existing single worker process, run one at a time.
* **Schedule (America/New_York):** existing ingest every 3 h now also runs procurement-source pulls (tender APIs 1–2×/day per portal, statistics weekly, FX daily); alert evaluation right after ingest (SQL only, target < 5 s); daily digest at 06:30 (after the briefing), weekly digest Monday 06:45, both with catch-up after sleep; analytics refresh after ingest (SQL, target < 10 s).
* **Ollama budget:** translation ≤ 25 items per cycle and ≤ 10 min per cycle, only when no Ask request is waiting (Ask keeps priority on the existing model lock); digests ≤ 1 model call per watchlist section with the Phase 4 output caps; no new model, no reload (same `num_ctx` as the classifier).
* **Memory/disk:** worker RSS must stay within +100 MB of today's (tracked in `job_runs.detail.max_rss_mb`); database growth ceiling set after the 5B measurement (target < 500 MB/year); retention rules per table; backups cover all new tables.
* **Resilience:** a failing source never blocks others (existing per-feed health); every new job writes `job_runs`; stale data is labelled; bulk loads are idempotent (`dedupe_key`).
* **Privacy/security:** watchlists reveal what the user cares about → stored locally only, never sent to external services, excluded from evaluation snapshots/exports unless requested; write endpoints are authenticated (D1) and rate-limited with the existing buckets (forwarded-address handling unchanged); digest Atom feeds use unguessable per-watchlist tokens; retrieved text stays untrusted data (no instruction following); no change to Tailscale Serve, the production gateway or other applications.
* **Licences/ToS:** attribution stored and displayed per source; non-commercial or share-alike terms recorded and respected; anything not clearly permitted stays link-only.

## 8. Validation criteria (summary)
1. **No regression:** backend 100/100, Ask 229 passed (+13 documented xfails), browser 110/110, type check clean, at every phase.
2. **Evidence integrity:** audit query "confirmed without official evidence" = 0; status changes always have a `status_history` row with evidence; analytic signals never counted as confirmed; no unlabelled FX conversions anywhere (tests on API, digest, Ask).
3. **Multilingual:** labelled test sets per language (stage/kind, currency, translation fidelity); original text preserved byte-for-byte; English summary labelled as machine translation.
4. **Alerts/digests:** replay tests, dedupe, status-upgrade alerts, quiet when nothing changed; every digest statement cited and checker-validated.
5. **Analytics honesty:** coverage meter and sample sizes on every comparison; suppression below threshold; a test that a high-coverage country cannot outrank a low-coverage one purely through source density.
6. **Performance/ops:** per-job time and memory budgets above; API p95 < 300 ms on cached analytics; Ask live evaluation within 15 % of Phase 4 final.
7. **Security:** write endpoints authenticated, spoofed forwarded headers still ineffective, injection tests on every new text field, no secrets in logs.
8. **Reporting:** a `docs/PHASE5_REPORT.md` with measured results (not estimates), including first-run results of untouched sets.

## 9. Decisions needed from you before implementation
| # | Decision | Recommendation |
|---|---|---|
| D1 | **Who uses watchlists?** A single shared workspace vs per-user accounts. Writes need some authentication because the app is reachable on the tailnet | Single shared workspace; write actions protected by one workspace token kept in the browser. Accounts only if several people need private lists |
| D2 | **Delivery of alerts/digests.** In-app inbox + printable digest + Atom feed (no outbound services) vs also email/push | In-app + Atom first; email/ntfy/webhook only if you provide the account/endpoint (needs credentials and an outbound channel — not added without your say-so) |
| D3 | **Wave-1 languages** | es, fr, de, pt, it, pl, tr; Korean/Japanese/Russian/Chinese/Arabic in a later wave |
| D4 | **Indicative currency conversion** shown at all? | Yes, labelled, ECB rates only, original amount always first |
| D5 | **Company press releases as `announced`** (never `confirmed` alone) | Yes |
| D6 | **Source scope for 5B** — confirm the candidate list (TED, UK Find a Tender, AusTender, CanadaBuys, SIPRI, NATO, EDA, ECB) or add/remove countries you care about most | Start with those; add per your priorities after the probe results |
| D7 | **Analytics before data volume?** Because stored coverage is US-heavy today, comparison views are only meaningful after 5B/5C | Ship the views in 5D behind the coverage meter/thresholds; accept that they are sparse until sources land |

## 10. Risks
* **Source terms/volume unknown until probed** → probe-first adoption, per-source budgets, link-only fallback.
* **Coverage bias** (US ≈ 50 %) can mislead comparisons → coverage meter, thresholds, wording ("in GDI's coverage").
* **Translation/terminology errors** → validator, original always shown, labelled machine translation, per-language labelled tests, conservative `confirmed` rules.
* **Resource contention on a shared 16 GB machine** → one-job-at-a-time worker, capped model use yielding to Ask, measured budgets, kill-switch settings per job.
* **Scope creep** → each sub-phase has exit criteria; the plan changes only through review.
