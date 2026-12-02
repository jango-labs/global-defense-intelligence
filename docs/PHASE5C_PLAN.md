# Phase 5C plan: official ministries, industry announcements, regional press, multilingual evidence

Status: **approved 2026-11-16 (P1-P5 as recommended: wave-2a languages sv/no/fi/nl/ko/ja added, state media included flagged and capped at `reported`, trade press headline+snippet+link only, local translation only, six stop-for-review steps).** Implementation proceeds one step at a time, starting with 5C-1. Builds on 5A (evidence ladder, watchlists, alerts) and 5B (TED, UK, AusTender, SIPRI; commit `46cc5ce`).

## 0. Principles (unchanged and binding)
* Every country is first-class. No source, currency, procedure or ranking assumes US structures (no "FPDS-like" fields, no USD default, no "prime/sub" assumption). USAspending is just one national feed among many.
* Evidence ladder stays: signal < anticipated < reported < announced < confirmed. `confirmed` still requires an official evidence row (government, intergovernmental, regulator, statistics). Company releases cap at `announced`; trade press caps at `reported`. Enforced in code, DB triggers and the audit endpoint exactly as today.
* Original text is never overwritten. Translation is a derived, labelled, regenerable field.
* Retrieved text is untrusted data. The model extracts and translates; it never supplies amounts, dates, parties or citations that are not present in the source text, and every extracted field must be verifiable as a substring/pattern in the original.
* Respect robots.txt (RFC 9309), terms, paywalls. Link-only when automation is disallowed (as with CanadaBuys). No new heavy services; reuse PostgreSQL, the worker loop, Ollama routing and shared components. Cinematic UI unchanged; additions are inside existing panels and the layer switch.

## 1. Scope and source classes
| Class | Examples (candidates, each probed before adoption) | Max status | Evidence class |
|---|---|---|---|
| A. Defence ministries / armed-service press rooms | UK MoD (gov.uk Atom), Australia Defence, Canada DND (news RSS, if robots permit), France Ministère des Armées / DGA, Germany BMVg / BAAINBw, Poland MON / Agencja Uzbrojenia, Netherlands Defensie, Norway FMA, Sweden FMV, Finland, Spain, Italy, Turkey SSB, India PIB (MoD), Japan MoD/ATLA, South Korea DAPA, Brazil gov.br/defesa, Israel IMOD, Gulf and African ministries where a feed exists | confirmed (when the release itself states the award/signing) | government |
| B. National procurement authorities beyond 5B | national portals with open APIs/OCDS (probe: PL, NO, NL, ES, IT, FR BOAMP, BR, KR, CO, CL, MX, ZA, IN where permitted) | confirmed for awards, anticipated for tenders | government |
| C. Manufacturer / contractor newsrooms | Rheinmetall, KNDS, Thales, Leonardo, Saab, BAE, Airbus D&S, Hanwha, KAI, HII, Elbit, Embraer, Tata/L&T, Mahindra Defence, Aselsan, Baykar, EDGE, Denel and similar (RSS/Atom or press pages only) | announced | company |
| D. Regional defence trade press | feeds only where terms permit headline + snippet + link (no full-text copy) | reported | media |
| E. Statistics/intergovernmental | NATO, EDA, UN Register, if a machine-readable file is found (deferred from 5B) | confirmed (as statistics) | intergovernmental/statistics |

Adoption rule: a source is added only after a recorded probe (robots, licence, auth, format, volume, language, update cadence) in `docs/SOURCES.md`, and shipped as one small connector + one YAML entry. Target for 5C: at least 40 sources over at least 30 countries across at least 5 regions; if probes show fewer are lawfully automatable, the coverage meter says so and we do not pad it.

## 2. Architecture
```
sources.yaml (kind, access: rss|atom|api|ocds|html-list|link-only, lang, country, licence, cadence, reliability tier)
   -> fetchers (conditional GET, ETag/Last-Modified, robots cache, per-host rate limit, size cap)
   -> raw_documents  (url, fetched_at, content_hash, original_lang, original_title/text excerpt, http meta)   [existing articles table reused where possible]
   -> normalise (language detect, dedupe by canonical URL + content hash + near-duplicate title shingles)
   -> relevance classifier (section 5)
   -> extraction (rules first, model second, validator always)  -> candidate procurement_events / event updates / entity links
   -> evidence rows (class from source, quote span stored)      -> status via status.max_allowed
   -> lifecycle linker (section 6)  -> watch/alert evaluation (existing)
```
Reuse: `sources`, `ingestion_errors`, `articles`/entities, `upsert_event`, `status`, `currency`, `fx`, `watch`. New tables are small:
* `source_health` (source_id, last_ok_at, last_error, items_24h, items_7d, median_lag_hours, robots_state, next_due_at).
* `document_translations` (document_id or event_id, target_lang='en', text, engine, model, created_at, source_text_hash); regenerated when the hash changes.
* `procurement_identifiers` (event_id, scheme, value, issuer_country) for lifecycle linking.
* `source_reliability` is a column on `sources` (tier 1-4 plus a short rationale), not a new table.

## 3. Multilingual ingestion and evidence-preserving translation
* Store `original_lang` (detect with a small stdlib/heuristic or `langdetect`-class pure-Python package only if it passes a dependency review; otherwise rely on source-declared language plus script/stopword heuristics) and the original text excerpt untouched.
* Wave-1 languages stay es, fr, de, pt, it, pl, tr (D3). Wave-2 proposal for approval: ru, uk, ar, ko, ja, zh, hi, id, fa, he, sv, no, fi, nl. Each wave needs a labelled test set before enabling.
* Translation: local Ollama model only (no external translation API, nothing leaves the Mac). Run lazily: only for items that pass relevance, only when displayed or needed by an alert, cached by text hash, capped per cycle. The UI always shows original first with the English rendering labelled "machine translation".
* Verification of translated/extracted facts: numbers, currency codes, dates and proper nouns extracted from the translation must appear in the original text (after normalisation). A mismatch discards the extraction and keeps the document as `signal` with the original only.
* Keywords/watchlists match original and English text, plus alias tables for entities in native scripts (extends existing entity aliases).

## 4. Official identifiers and currencies
Store whatever each country uses, never coerced to a US shape: TED notice/procedure id and OCDS `ocid`, UK notice ref, AusTender CN id, national contract numbers, framework/lot ids, NATO NSPA/NCIA references, NSN/NCAGE where present. Amounts keep original currency and magnitude rules from 5A; ECB conversion stays indicative and only where a rate exists.

## 5. Stronger defence relevance classification
5B's rule is buyer words + CPV. 5C replaces it with a layered, auditable classifier:
1. Hard rules (cheap, deterministic): defence-body buyer lexicon (extended multilingual), military CPV/NATO codes, civil-buyer exclusions, source-level priors (a MoD feed is relevant by construction).
2. Entity/keyword features: known manufacturers and programme names from the knowledge graph, platform vocabulary per language.
3. Local-model tiebreak only for the uncertain band, with a strict JSON schema; result is a score plus a fixed reason code, never free-text facts.
4. Output stored as `defence_basis`, `defence_score`, `defence_rule_version`. Changing the rule bumps the version and `reclassify` replays it over stored items (as in 5B) with a dry-run report before deleting anything.
5. Evaluation: a labelled set of at least 400 notices/articles across at least 12 countries and 8 languages, written separately from the rule, with a held-out third. Acceptance targets are in section 11; the manual precision sample from 5B (CPV-only about half false positives) becomes a regression case.

## 6. Procurement lifecycle linking
* A `lifecycle_id` groups events (requirement, tender, award, contract, amendment, delivery) only when linked by an official identifier match (same procedure id / ocid / framework + lot / contract number, or an explicit "related notice" reference in TED/OCDS). 
* No fuzzy "same buyer and similar title" auto-link. Such pairs appear as `possible_link` suggestions with the evidence shown, clearly marked unverified, and never change status or counts.
* Linking never raises a status by itself; the tender stays `anticipated`, the award `confirmed`. The timeline in the country/entity panel shows the chain with each step's own status and source.
* Backfill: re-link TED/UK/AU history by identifiers (cheap SQL); report how many links were found.

## 7. Source coverage, freshness and reliability indicators
* `source_health` drives a per-source and per-country freshness state: fresh (<= 2x cadence), stale, failing, link-only, none.
* Coverage meter (existing concept) extended: per country, number of adopted sources by class, last successful item, and an explicit "no adopted feed" statement. The globe's Procurement layer gets a coverage mode so gaps are visible rather than implied as zero activity.
* Reliability tier (1 primary official record, 2 official announcement, 3 company, 4 trade press) is displayed next to each item and never merged into a single score. Corroboration count (independent sources for the same event) is shown, but corroboration by press does not promote a status.
* Sources panel: licence, attribution, cadence, health, robots state.

## 8. Geographic coverage gaps (honest handling)
Probe results decide what is possible; gaps are reported, not hidden. Expected hard areas: much of Africa and Central Asia (few open feeds), China/Russia/Iran/North Korea (official sources are announcements, not procurement records; state media is labelled as such, reliability tier 2 with a "state-controlled source" flag), Gulf states (company/ministry news rather than portals), India/Japan/Korea (partial, mixed languages). Each such country gets the coverage statement plus whatever company/regional-press signals exist, capped at `reported/announced`. A balance report (share of items and sources per region) is part of the 5C report, with the US share stated.

## 9. Scheduling and resource management (Mac Mini M4, 16 GB, shared)
* Same single worker loop. Per-source cadence from YAML (default 6 h, ministries 2 h, trade press 3 h, statistics weekly); jitter; global concurrency 2; per-host 1 request / 2 s; response cap 2 MB; conditional GET so unchanged feeds cost almost nothing.
* Translation and model extraction run in a bounded queue: at most N items per cycle (default 20), only after relevance, paused when Ollama is busy or system load is high, and always behind the interactive Ask GDI path.
* Budgets to verify with measurements: worker RSS +<= 100 MB, steady-state DB growth <= 20 MB/week, a full cycle < 5 min, no sustained CPU above one core, no new daemons or dependencies without review.
* Backoff and circuit breaker per source (3 failures -> exponential delay, surfaced in `source_health`); a failing source never blocks others.

## 10. Safety
* Prompt-injection: fetched pages go through the existing untrusted-text pipeline; model output is schema-validated and fact-checked against the source span; instructions in pages are ignored and flagged.
* No full-text redistribution of paywalled or trade-press content: title, short snippet, link, timestamp only.
* Company claims carry a visible "company announcement, not independently confirmed" label.
* Admin/workspace-token protection for write paths unchanged; no credentials added.

## 11. Tests and acceptance criteria
Tests (each connector tested from real trimmed fixtures, offline):
* Connector tests per source class; robots/link-only enforcement; conditional GET; size caps; dedupe; partial failure isolation.
* Status safety: company/press items can never reach `confirmed`; ministry release confirms only with an official evidence row; DB trigger and audit remain at 0 violations; property-style test over random source/status combinations.
* Translation: original preserved byte-for-byte; extraction rejected when numbers/dates are absent from the original; injected instructions in text have no effect.
* Relevance classifier: labelled set with held-out split, per-language and per-region metrics, regression of every 5B false positive/negative.
* Lifecycle: identifier-based linking only; fuzzy pairs never linked; status never changes by linking.
* Load: simulated 50-source cycle within the budgets above; Phase 4 Ask suite (229/13/1) and the browser suite (148 + new checks) stay green.

Acceptance (all measured and reported, not assumed):
1. At least 40 adopted sources, 30 countries, 5 regions, each with a recorded probe; non-adopted candidates listed with the reason.
2. 0 confirmed events without official evidence; 0 company/press items above their cap.
3. Relevance on the held-out set: precision >= 0.90 and recall >= 0.80 overall, and no language or region below precision 0.80 (if a slice misses, it is reported and that slice's items are shown as `signal`, not hidden).
4. Lifecycle: 0 auto-links without an identifier match; link precision on a hand-checked sample of 50 links >= 0.95.
5. Translation fact-check: 0 accepted extractions whose amount/date is absent from the original on the test set.
6. Every source shows licence, tier, freshness; every country shows a coverage statement.
7. Resource budgets in section 9 met on live measurements.
8. Existing functionality and the cinematic UI unchanged (all prior suites green).

## 12. Delivery order (stop for review after each)
* 5C-1: source registry extensions, `source_health`, coverage/freshness API and UI; probes for classes A, B, E; first ministry and national-portal connectors.
* 5C-2: manufacturer and trade-press connectors (class C, D) with caps and labels.
* 5C-3: multilingual layer: detection, lazy translation, verified extraction, wave-1 test sets.
* 5C-4: relevance classifier v2 with labelled set and reclassify dry-run.
* 5C-5: identifier-based lifecycle linking and timeline.
* 5C-6: balance report, load measurement, docs, report.

## 13. Decisions for you
* P1: Approve wave-2 languages (ru, uk, ar, ko, ja, zh, hi, id, fa, he, sv, no, fi, nl) or keep wave-1 only for 5C. Recommended: add sv, no, fi, nl, ko, ja now (clean feeds); defer ru, ar, zh, fa, hi, id, he to a later wave with native-speaker review.
* P2: State-controlled media (e.g. official agencies of non-democratic states): include as clearly flagged tier-2 announcements, or exclude. Recommended: include flagged, capped at `reported`.
* P3: Trade press: headline + snippet + link only (recommended) or exclude class D.
* P4: Translation engine: local Ollama only (recommended) or also permit an opt-in external API later.
* P5: Delivery as six stop-for-review steps (recommended) or two larger steps.
