# Phase 5 report: Global Defense Market Intelligence

Status: **5A (foundations) and 5B (international procurement + statistics) complete and deployed.** 5C–5E are not started; they follow `docs/PHASE5_PLAN.md` after review.
Decisions D1–D7 in the plan were approved as recommended and are implemented as written.

## What 5A delivers

| Area | Delivered |
|---|---|
| Evidence model | `procurement_events`, `procurement_evidence`, `procurement_status_history`. Five statuses: confirmed, announced, reported, anticipated, signal. |
| Never-promote rule | `confirmed` requires official evidence: checked in code (`market/status.py`), by deferred PostgreSQL constraint triggers (insert/update of an event; delete/update of evidence), by a CHECK tying `is_official` to the evidence class, and by `GET /api/market/audit`. Company statements alone cap at `announced`; tenders/budgets at `anticipated`; analysis-only at `signal`. |
| Currencies | `market/currency.py`: original amount + currency preserved; ambiguous symbols (`$ ¥ kr Rs`, "dollars", "francs", "kroner") resolve only from an explicit qualifier or a buyer-country hint, otherwise currency is NULL and flagged; language-dependent magnitudes (billion/billón/Billion) and ambiguous digit grouping leave the amount unset. |
| FX | `market/fx.py`: ECB reference rates (1,885 rates, 29 currencies, loaded). Conversions are labelled indicative, need both rates within 7 days of the record date, and are never applied to ambiguous currencies. |
| Language | `market/lang.py`: script + stop-word detector for en es fr de pt it pl tr and ko ja zh ru uk ar; no new dependency. Source language is preserved. (Translation to English is 5C.) |
| Events | The 1,119 existing contracts are mirrored into events (1,103 confirmed from official USAspending records, 13 reported and 3 reported-tender from articles). A media-sourced row can never be confirmed, whatever its stored status. |
| Watchlists | Country, contractor/programme (children and merged duplicates included), keyword, technology, domain, region. Up to 20 lists × 40 items. |
| Alerts | Triggers: new, status upgraded, deadline near; minimum evidence level; optional matching news reports (labelled "Media report", never given a procurement status). Incremental cursors, first evaluation starts from now (no historical flood), unique dedupe key, 200-new-alert cap per run without losing the remainder. In-app inbox, header badge, read-only Atom feed. |
| Access control | Reads open (as the rest of GDI on the tailnet); writes need `GDI_WORKSPACE_TOKEN` (404 if unset, 401 if wrong, 30 writes/min). The token was generated into `~/GDIState/gdi.env` (mode 0600) and is not printed anywhere. |
| UI | **Watch** header button (with new-alert badge) opens a left glass panel like Ask GDI; the two never open together. Alerts tab, Watchlists tab (create/edit/delete/preview 30 days), an evidence-label legend, "Watch" buttons on country panels and contractor profiles, `Announced` and `Signal` badges. Globe, timeline, profiles and graph are untouched. |
| Worker | `market_cycle` after each ingest: sync events, refresh ECB rates (first time, then on the daily full refresh), evaluate alert rules. Measured at 2.2 s including the first rate download. |

## Measured results

| Check | Result |
|---|---|
| Backend tests (gdi_test) | **137 passed** (100 existing + 37 new: status invariants incl. database-level rejection, backfill reconciliation, alert dedupe/upgrade/cap/min-status/entity-children/region, FX, API auth and validation, Atom escaping, currency, language) |
| Ask GDI suite (gdi_eval) | **229 passed, 13 xfailed (documented), 1 skipped**: identical to Phase 4 |
| Backfill reconciliation | 1,119 contracts → 1,119 events; by status 1,103 confirmed / 16 reported; audit: 0 confirmed without official evidence, 0 events without evidence, 0 without history |
| Currency labelled set | 210/210 exact. **Caveat: author-written and tuned against, so a development set, not an accuracy estimate.** Includes ambiguous cases that must stay NULL. |
| Currency held-out set | Written after tuning, not used to tune: **39/40** on first run. The one miss was a real defect: `DKK 2,5 mia.` returned 2.5 (the unknown magnitude word was ignored). Fixed (Nordic units added, plus a guard that blanks the amount when a magnitude-like word follows an unrecognised unit); the set is now development too. A fresh untouched set is needed before any accuracy claim. |
| Legacy bare-`$` correction | Phase 3 read every bare `$` as USD. Re-read under the new rules, 7 article-sourced events now have currency unspecified (previously USD), 1 is AUD, 1 GBP; all 1,103 official awards stay USD. |
| Browser suite | **135/135** (110 Phase 4 checks unchanged + 25 new Watch checks). The first run was 133/135: both misses were my test comparing text the CSS renders uppercase; fixed the test, not the app. |
| Database | 29 MB → 32 MB; worker RSS 75 MB; API RSS 103 MB. No new service, no new dependency, no extra process. |

## Browser

The Phase 4 suite (110 checks) is unchanged and was re-run with the new block of Watch checks (unlock with a wrong/right token, create/preview/edit/delete, an alert inbox rendering from a stubbed payload so no synthetic rows touch the live database, status badges verbatim, ambiguous currency flagged and not converted, Ask/Watch exclusivity, country shortcut, mobile sheet, console errors). Result: 135/135 (log `~/GDIState/logs/e2e-phase5a-2.log`, screenshots in `docs/screenshots/phase5/`).

## Known limitations and honest caveats

* No new procurement sources yet (5B). Until then, Watch matches the existing 1,119 events and articles; only the 16 article-sourced ones can ever show a status other than confirmed.
* Alerts are armed at the first ingest cycle after a list is saved; a list saved just before a cycle may start from that cycle's moment, never earlier.
* Keyword matching is case-insensitive substring over title, English title and description (events) or title and feed excerpt (articles); it does not stem or translate.
* `amount_changed` alerts are deferred to 5B (events do not change amounts yet).
* The workspace token lives in the browser's local storage once entered; anyone with the token can edit the single shared workspace. This is the approved D1 trade-off for a personal, tailnet-only tool.
* Language detection is heuristic and used only for metadata until 5C.
* The currency parser reads one stated amount; ranges ("€2–3 billion") and amounts spelled out in words are not parsed.

## Not changed

Globe, timeline, country panels, contractor profiles, knowledge graph, Ask GDI pipeline and cache; Tailscale route; the production gateway and other applications.


---

# 5B: international official procurement and statistics

## Source probe results (run 2026-11-13; every candidate was tested before adoption)

| Source | Result | Decision |
|---|---|---|
| EU TED (search API v3) | Works anonymously, structured JSON, multilingual titles, values with currency, winners. robots.txt: none. Licence terms could not be machine-verified (site is script-rendered); stored as "EU Publications Office open data", with attribution and a link to every notice. | **Adopted** |
| UK Find a Tender (OCDS) | Works anonymously; 7-10 pages of ~1 MB per 30 days; intermittent 5xx under bursts (handled by retry and partial results). OGL v3.0 stated by the UK government. Only about 3 MoD-related award notices per month appear here (the UK MoD mainly uses other portals). | **Adopted**, low yield |
| AusTender (OCDS) | Works anonymously (`/ocds/findByDates/contractPublished`), CC BY 3.0 AU stated in each response. Buyer is the `procuringEntity` party. | **Adopted** (Defence group buyers, AUD 1 m or more) |
| CanadaBuys open data | Files exist, but the site's robots.txt disallows automated access for generic agents (checked with the RFC 9309 parser). | **Not fetched**; kept link-only and documented |
| SIPRI Military Expenditure | Public Excel file on the database page (non-commercial use with attribution; commercial use must be licensed). Parsed with the standard library (no new dependency). | **Adopted** (weekly check) |
| SIPRI Arms Transfers | Query-based database with no static bulk file found. | **Not adopted** (no table built) |
| NATO defence expenditure | Published as PDF tables only; parsing needs a PDF dependency. | **Deferred** to 5D (NATO figures overlap SIPRI for members) |
| EDA defence data | Page found; no machine-readable file located in the probe. | **Deferred** |
| Other national portals (PL, NO, NL, ES, IT, BR, KR) | Not probed yet; TED already covers EU/EEA buyers. | 5C+ if wanted |

## What was built

* **Connectors** (`market/feeds/`): `ted.py`, `ocds.py` (UK and AU), `sipri.py`, scheduled inside the worker's existing market step: at most every 6 h per feed, SIPRI weekly, first run backfills 30 days (TED/UK) or 14 days (AU), later runs look back 4 days (idempotent). Failures are isolated and logged to `ingestion_errors`; a partially fetched paged feed keeps its pages and is retried next cycle.
* **Defence relevance rule** (`market/defence.py`): public portals carry every public buyer, and CPV division 35 is used by municipalities, police, fire services and utilities. A notice is kept only if the buyer is a defence body (multilingual patterns) or its CPV is specifically military (vehicles, warships, aircraft, military-vehicle maintenance, defence services); weapons/ammunition count only with a defence buyer; clearly civil buyers (municipality, police, fire service, university, research institute) are dropped whatever the CPV. The basis (`buyer`, `cpv`, `buyer+cpv`) is stored on each event. `feeds.reclassify` re-applies the rule after a change.
* **Status**: contract award notices are `confirmed` (official record of the award); contract and prior-information notices are `anticipated` (a tender is never an award). TED's own English title is stored as `title_en`; the original-language title is kept first.
* **Budgets**: `budget_figures` (SIPRI constant US$, current US$, share of GDP), 25,619 figures for 168 countries, with unit, price basis and attribution. Unmatched names (Czechoslovakia, USSR, Yugoslavia, GDR, North Yemen, European Union) are skipped and reported, never mapped by guess.
* **Sources view data**: `sources.licence` and `sources.attribution` (shown wherever data from a source is displayed).
* **API**: `GET /api/market/overview` (per-buyer-country counts, coverage meter, per-source licence and volume, latest budget per country), `GET /api/market/countries/{iso2}` (status/stage mix, sources, top suppliers, budget series, explicit coverage statement).
* **UI**: globe **News / Procurement / Budget** layer switch in the legend (colours by official records per buyer country, or latest military spending; the note states that uncoloured countries are a coverage gap and the non-US share); a collapsible **Procurement & budget** section in each country panel (evidence badges and filters, original-language title with the source's English title, supplier, original amount first and a labelled ≈ indicative conversion only when an ECB rate exists, deadline, link to the notice, sparkline of military expenditure with attribution, and a plain statement when no adopted feed covers the country).
* **Alerts**: "new" alerts apply only to records announced in the last 14 days, so a source backfill can never flood the inbox.

## Measured results

| Check | Result |
|---|---|
| Backend tests | **174 passed** (137 + 37 new: defence rule table incl. real false positives, TED/OCDS/SIPRI mapping from real trimmed samples, upsert caps and idempotency, no-downgrade, partial fetch, reclassify, market APIs, backfill alert guard) |
| Ask GDI suite | 229 passed, 13 xfailed, 1 skipped (unchanged) |
| Browser suite | **148/148** (135 + 13 new market checks) on the first 5B run; re-run after reclassification and restart: **148/148** |
| Stored events | 1,407: US 1,103 (USAspending, confirmed), TED 229 across 25 buyer countries, AusTender 56, UK 3, plus 16 media-reported; statuses 1,315 confirmed / 76 anticipated / 16 reported |
| Countries with official procurement records | **28** (exit criterion: at least 15) |
| Non-US share | **22 %** of stored events (307 of 1,407). Honest reading: this is dominated by 1,103 US awards from the 200-day USAspending backfill; per month the non-US feeds add roughly 230 TED + 56 AU + 3 UK records. The US-heavy skew is reduced, not removed. |
| Audit | 0 confirmed events without official evidence; 0 without evidence; 0 without history |
| Fetch cost | TED ~22 s, AusTender ~48 s, UK ~18 s, SIPRI ~6 s for the initial backfill (97 s total); steady state is 4-day windows every 6 h; worker RSS stayed far under the +100 MB budget; database 32 → 39 MB (budget figures 25.6k rows plus events) |
| Currency on non-US events | 150 of 229 TED have a published currency (EUR, PLN, CZK, RON, SEK, NOK, DKK, HUF); 79 TED notices carry no value; amounts are never converted unless a rate exists |

## Precision of the defence rule (small manual audit, not a validated estimate)

A random sample of 40 stored TED events was read by hand before the last rule revision. Events whose buyer is a defence body were all defence-body procurement, although some items are mundane (training dolls, promotional goods, life jackets): they are "bought by a defence body", not necessarily defence equipment. Of 6 events matched by CPV alone, 3 were civil (an ocean-research robot, a chamber of commerce, a space agency). Exclusions for research bodies, chambers and space agencies were added and the stored events re-evaluated (3 removed). The CPV-only basis therefore remains the weakest (confidence 0.6, shown as such in `defence_basis`), and some genuine defence notices from buyers whose names the rule does not recognise, or with non-military CPV codes, are missed. Treat counts as indicative, not exhaustive.

## Limitations carried forward

* Coverage is EU/EEA + Australia + United Kingdom + United States. Canada is blocked by its robots.txt; Asia, Africa, the Middle East and Latin America have no adopted official feed yet (5C: MoD announcements, regional press, company announcements).
* A tender and its later award notice are not linked into one procurement lifecycle (they are separate events); linking needs a procedure identifier mapping and is future work.
* The UK portal yields few MoD records; the UK Defence Sourcing Portal was not probed.
* Arms transfers (SIPRI TIV), NATO and EDA tables are not loaded.
* Keyword watches match on original and English titles only; no translation of original titles beyond what TED publishes.


## Final validation and deployment status (5B)

* Browser suite after the final rule revision, reclassification and service restart: **148/148**, run to completion without interruption (includes the News / Procurement / Budget layer switch, country sections for Germany and Algeria, the Canada link-only check and zero console errors).
* Backend: **174 passed**. Ask suite unchanged.
* Evidence audit (`/api/market/audit`): 0 confirmed events without official evidence; direct SQL check agrees (0).
* Defence filter consistency: all 288 stored TED / UK / AusTender events re-evaluated against the current rule: 0 inconsistencies (TED/UK re-derive the same `defence_basis`; AusTender events all have a defence buyer). Newly ingested records pass through the same `classify` / `buyer_is_defence` functions at ingest.
* Live totals at validation time: 1,413 events, 28 countries with official records, 310 non-US events (ingestion continues, so counts drift upward).
* Deployment: migration `d7c1b2a90f12` applied to live, test and eval databases; API and worker restarted on the new code; backup `gdi-pre-phase5b.dump` taken first. Tailnet route and other apps untouched.
* Known limitations: as listed above (CPV-only precision, no tender-to-award linking, no Canada, NATO/EDA/arms transfers not loaded, TED licence terms not machine-verified, US skew by event count).
* Commit: see the git log entry "Phase 5B" (hash recorded below).
* Commit ID: `46cc5ce`


---

# 5C-1: official ministries and source coverage / freshness

* **Probe** (`scripts/probe_ministries.py`, 2026-11-16): 80 candidate sites across 40+ countries and international bodies; robots.txt honoured, 403s not worked around, unreachable robots.txt treated as disallow. Yield was low: **10 feeds in 8 countries adopted** (UK DE&S, Dstl, DIO; Brazil, Singapore, Kenya, Hungary, Indonesia, Ghana, Ecuador). Per-site reasons for every non-adopted candidate are in `docs/SOURCES.md`; they are gaps for a second pass, not conclusions.
* **Ingest**: the existing RSS pipeline is reused (no new connector). Original-language text is preserved (pt, hu, id, es). Kenya's robots.txt was unreachable at the first run, so it shows `degraded` until it succeeds.
* **Coverage and freshness**: `GET /api/coverage` and `source_coverage` on `/api/market/countries/{iso2}`; states fresh / quiet / degraded / failing / unknown / link-only. A `source_health` table was not added because per-feed health fields already exist. Live at validation: 35 of 240 countries have an adopted official feed or procurement source, 33 with a fresh item; U.S. sources are 15% of automated sources; Canada remains a gap.
* **UI**: coverage summary in the Sources view; per-country source chips with freshness state in the Procurement & budget section.
* **Tests**: backend **176 passed** (174 + 2); browser **155/155** (148 + 7 new checks). One existing check ("article -> contractor profile") assumed GB articles carry a contractor chip; new UK feeds changed live data, so it now tries several countries.
* **Limits**: coverage counts only sources tied to a country (ministries, procurement buyers); general news outlets are not counted per country. Several robots-unreachable sites should be retried.

**5C-1 final validation (2026-11-16).** Commit `b259158` verified. Coverage API checked for every state (fresh, quiet, degraded, failing, unknown, link-only); statistics (SIPRI) and link-only sources do not count towards country coverage, so gaps (for example Canada) display as gaps. robots.txt restrictions stay enforced: disallowed paths are skipped, 403s are not worked around, and an unreachable robots.txt is treated as disallow (Kenya shows `degraded` until it succeeds).

---

# Watchlist trusted-device authentication

* Design, threat model and revocation: `docs/WATCH_AUTH.md`. Replaces the repeated token prompt with an HttpOnly `gdi_trust` cookie issued only on the private Tailscale path (allow-listed `Tailscale-User-Login`, no Funnel header, loopback peer verified as the Tailscale process). Loopback trust is off by default (`GDI_TRUST_LOOPBACK`). The Bearer workspace-token path and the existing rate limits are unchanged.
* **Live checks through the real tailnet URL**: session minted with correct cookie flags; cookie authorises reads and writes; no cookie gives 401; cookie replayed on localhost gives 401; forged `Tailscale-*` / `X-Forwarded-For` headers sent directly give 403; Lock invalidates the session server-side (a copied cookie is rejected); Sign out all devices revokes every earlier session; DELETE/PUT/state/evaluate without auth give 401; Bearer token still works.
* **Tests**: backend 9 new tests in `backend/tests/test_trust.py`.

---

# Animated GDI brand identity

* Design, assets and costs: `docs/BRAND.md`; evidence in `docs/screenshots/brand/` (sequence frames, before/after comparison, `perf-metrics.json`).
* Measured, 5 runs each, 1672x941: load to usable 141 ms before / 143 ms after / 161 ms with the intro; JS heap 23.8 / 22.9 / 27.1 MB; globe frame time median 16.7 ms and p95 16.7-16.8 ms in all three cases. The intro runs at 60 fps on desktop, tablet and phone. Not measured: GPU memory and per-process browser memory.
* Reduced-motion and no-canvas fallbacks show a static emblem image. Vitest: 6 tests.

---

# Final validation and deployment (2026-11-16)

* **Backend**: 185 passed. **Browser**: 183/183 against the rebuilt app, including the trusted-device block over the real Tailscale URL. **Vitest**: 6 passed.
* Deployed: postgres, api and worker running under launchd; `/api/health` returns 200 on localhost and on the Tailscale route; Ollama untouched and responding. The running `web/dist` is newer than every source file.
* **Known limitations**: the trusted-login allow-list lives in `gdi.env` (readable by same-user processes); the peer check depends on `lsof`/`ps`; GPU and per-process memory not measured; only 10 ministry feeds adopted; country coverage counts only sources tied to a country.



## Phase 5C-2 (summary)
See `docs/PHASE5C2_REPORT.md` for commits, measured coverage (74 sources, 39 countries, 5 regions, U.S. 9.5% of sources), relevance v2 held-out results (precision 0.890, recall 0.947, model-labelled and not human-verified), lifecycle links (55 verified by identifier, 9 unverified suggestions), resource measurements (290 s cycle, 112 MB peak) and known limitations. Regression: backend 262, vitest 6, browser 183/183, Ask suite 194 passed with the same 36 data-drift failures as the pre-5C-2 code.
