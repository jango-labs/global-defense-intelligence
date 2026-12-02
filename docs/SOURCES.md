# Sources, access and licensing notes

Verified live on 2026-11-12 with `backend/scripts/probe_sources.py` (HTTP status, parse, newest item, robots.txt). The registry is `backend/gdi/sources.yaml`; health is shown in the app (Sources) and at `GET /api/sources`.

## Policy

* **Only official RSS/Atom feeds** are fetched, with an honest user agent (`GDI-NewsReader/0.1 …`), conditional GET, ≥2 s between requests to the same host, and at most 3 concurrent fetches.
* **robots.txt is enforced** per RFC 9309: rules are parsed and obeyed; a 5xx or unreachable robots.txt means *disallow*; a 4xx robots.txt means *no rules* (RFC 9309 §2.3.1.3). U.S. DoD/service sites (defense.gov, af.mil, navy.mil, spaceforce.mil) return 403 for robots.txt to automated clients while publishing their RSS feeds for subscription, so they are ingested under this rule. Set `GDI_ROBOTS_DENY_ON_4XX=true` to apply the stricter legacy reading (those sources then stop).
* **Blocks are never bypassed.** A 401/403/429 on a feed is recorded as a failure and not retried around; no CAPTCHA solving, no paywall workarounds, no scraping of article pages.
* **What is stored:** title, link, publication date (UTC), author, the publisher's own feed excerpt (HTML stripped, ≤700 chars, boilerplate removed), feed categories, and the feed's image URL only where the feed supplies media for display. **Full article bodies are never fetched or stored.** Every item links to the original publication.
* **AI summaries** are generated only from that feed text and are labelled as AI summaries; otherwise the publisher excerpt is shown and labelled as such.
* Official government material is labelled *Official* in the UI and API (`source.kind = official`). GOV.UK content is under the Open Government Licence v3.0; U.S. Government works are generally public domain (third-party images in them may not be).
* Feed content from commercial publishers is used for personal, non-commercial research display with attribution and links. Before any wider distribution (sharing outside your tailnet, commercial use), confirm each publisher's terms; several (Defense Daily, Janes, Shephard, FlightGlobal) are subscription businesses.

## Active (fetched)

| Source | Type | Feed(s) | Articles stored | Notes |
|---|---|---|---|---|
| ASPI The Strategist | analysis | https://www.aspistrategist.org.au/feed/ | 30 |  |
| Air & Space Forces Magazine | journalism | https://www.airandspaceforces.com/feed/ | 9 |  |
| Airforce Technology | journalism | https://www.airforce-technology.com/feed/ | 10 |  |
| Army Technology | journalism | https://www.army-technology.com/feed/ | 10 |  |
| Asian Military Review | journalism | https://www.asianmilitaryreview.com/feed/ | 10 |  |
| Breaking Defense | journalism | https://breakingdefense.com/feed/<br>https://breakingdefense.com/tag/middle-east/feed/ | 31 |  |
| C4ISRNET | journalism | https://www.c4isrnet.com/arc/outboundfeeds/rss/?outputType=xml | 10 |  |
| Defence Blog | journalism | https://defence-blog.com/feed/ | 10 |  |
| defenceWeb | journalism | https://www.defenceweb.co.za/feed/ | 50 |  |
| Defense Daily | journalism | https://www.defensedaily.com/feed/ | 50 | Subscription publication; feed exposes headlines and short teasers only. Only those are stored. |
| Defense News | journalism | https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml | 10 |  |
| Defense One | journalism | https://www.defenseone.com/rss/all/ | 22 |  |
| DefenseScoop | journalism | https://defensescoop.com/feed/ | 10 |  |
| European Security & Defence | journalism | https://euro-sd.com/feed/ | 6 |  |
| IDRW (Indian Defence Research Wing) | journalism | https://idrw.org/feed/ | 30 |  |
| Military Africa | journalism | https://www.military.africa/feed/ | 10 |  |
| Military Times | journalism | https://www.militarytimes.com/arc/outboundfeeds/rss/?outputType=xml | 10 |  |
| Naval News | journalism | https://www.navalnews.com/feed/ | 10 | Returned 503 on the first probe, 200 on retry; health monitoring covers intermittent failures. |
| Naval Technology | journalism | https://www.naval-technology.com/feed/ | 10 |  |
| SpaceNews | journalism | https://spacenews.com/feed/ | 2 |  |
| The Diplomat | journalism | https://thediplomat.com/feed/ | 10 |  |
| The War Zone | journalism | https://www.twz.com/feed | 37 |  |
| ThePrint — Defence | journalism | https://theprint.in/category/defence/feed/ | 20 |  |
| USNI News | journalism | https://news.usni.org/feed | 30 |  |
| Zona Militar | journalism | https://www.zona-militar.com/feed/ | 20 | Spanish-language. Country/domain rules include Spanish terms; summaries stay in the source language unless an AI summary is generated. |
| U.S. Air Force | official | https://www.af.mil/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=1&max=20 | 20 |  |
| U.S. Army | official | https://www.army.mil/rss/static/1.xml | 32 |  |
| U.S. Department of Defense | official | https://www.defense.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=945&max=20<br>https://www.defense.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=9&Site=945&max=20 | 43 |  |
| U.S. DoD Contract Announcements | official | https://www.defense.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=400&Site=945&max=10 | 10 |  |
| U.S. Navy | official | https://www.navy.mil/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=1067&max=20 | 20 |  |
| U.S. Space Force | official | https://www.spaceforce.mil/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=1060&max=20 | 20 |  |
| UK Ministry of Defence | official | https://www.gov.uk/government/organisations/ministry-of-defence.atom | 20 | GOV.UK content is published under the Open Government Licence v3.0. |

## Evaluated, not fetched (link-only)

| Source | Type | Reason |
|---|---|---|
| Janes | analysis | Subscription service; robots.txt disallows the feed paths tried; no public RSS. Requires a licensed API agreement. |
| Army Recognition | journalism | No working RSS feed found (404). |
| Defense World | journalism | Excluded on credibility grounds: the feed (250 items) is dominated by automated stock-holding notices ('Shares acquired by ...'), not defense reporting. |
| Defense-Aerospace.com | journalism | Feed returns 403. Not bypassed. |
| FlightGlobal | journalism | Feed returns 403; subscription publication. |
| GovCon Wire | journalism | Feed returns 403 to automated clients (bot protection). Not bypassed. |
| Israel Defense | journalism | Feed returns 403. |
| National Defense Magazine | journalism | RSS endpoint returns 200 with zero entries. |
| Shephard Media | journalism | No public RSS feed found (404 on known paths); largely subscription content. |
| The Defense Post | journalism | Feed returns 200 with zero entries to automated clients. |
| The Times of Israel | journalism | robots.txt disallows the feed for generic agents. |
| European Commission DG DEFIS | official | Feed returned 429 then 404. |
| European Defence Agency | official | No RSS endpoint found (404). |
| India PIB — Ministry of Defence | official | RSS returns 403 to automated clients. |
| NATO | official | Former RSS endpoints return 404; no current public feed found. Scraping the news page is not attempted. |

## Regional coverage

* Europe & NATO: European Security & Defence, UK MoD (official), plus trade press. NATO, EDA and DG DEFIS publish no working public feed (link-only).
* Asia-Pacific: The Diplomat (filtered), ASPI The Strategist (filtered), Asian Military Review, IDRW and ThePrint (India).
* Middle East: Breaking Defense Middle East feed; Israel-based outlets evaluated but blocked (403 / robots).
* Africa: defenceWeb, Military Africa.
* Latin America: Zona Militar (Spanish).

Gaps worth closing with licensed APIs or additional permitted feeds: Japan MoD, Korea, Gulf ministries, Brazil/Mexico ministries, Janes (licensed API).

## Enrichment channels (Phase 4)
| Channel | Status | Notes |
|---|---|---|
| USAspending.gov API (`/api/v2/search/spending_by_award/`) | adopted | Official U.S. award records, public API, no key; DoD prime awards ≥ $7.5M, new awards only; 1 s pacing. |
| GOV.UK Content API | adopted | Full text of UK MoD announcements, Open Government Licence v3.0; licence and URL stored per text. |
| defense.gov contract announcement pages | not used | HTTP 403 (bot protection); feed carries teasers only. Not bypassed. |
| UK Contracts Finder | evaluated, not adopted | No suitable buyer filter for MoD-only retrieval. |


## Phase 5B: international official procurement and statistics (probed 2026-11-13)

| Source | Access | Licence / terms | Notes |
|---|---|---|---|
| TED (EU) | Search API v3, anonymous | EU Publications Office open data (exact terms not machine-verified); attribution + link shown | Military CPV or defence-body buyer filter; contract/prior-information notices `anticipated`, award notices `confirmed` |
| UK Find a Tender | OCDS API, anonymous | Open Government Licence v3.0 | MoD bodies / military CPV; few records per month |
| AusTender | OCDS API, anonymous | CC BY 3.0 AU | Defence group buyers, AUD 1 m or more |
| CanadaBuys | Open-data CSVs exist | robots.txt disallows generic agents | **Not fetched**; link-only |
| SIPRI Military Expenditure | Public Excel file | Non-commercial use with attribution; commercial use must be licensed | Weekly; budget statistics only |
| SIPRI Arms Transfers / NATO / EDA | No static machine-readable file (SIPRI TIV), PDF-only (NATO), not found (EDA) | n/a | Deferred |


## Phase 5C-1: official defence ministries and agencies (probed 2026-11-16)

Method: `scripts/probe_ministries.py` checks robots.txt (RFC 9309, same rules as ingestion), discovers feeds from each homepage's `<link rel="alternate">`, fetches and parses them, and reports item counts and newest dates. 80 candidate sites in 40+ countries and international bodies were tried; discovery was deliberately conservative (no scraping of pages, no workarounds for 403s, robots.txt that cannot be fetched is treated as disallow).

**Adopted (10 feeds, 8 countries):** UK DE&S, UK Dstl, UK DIO (OGL v3.0); Brazil Ministério da Defesa (pt); Singapore MINDEF; Kenya MoD; Hungary honvedelem.hu (hu); Indonesia Kemhan (id); Ghana MoD; Ecuador Ministerio de Defensa (es).

**Not adopted, with the reason found:**
| Result | Candidates |
|---|---|
| robots.txt disallows our agent | Taiwan MND, South Korea MND |
| robots.txt unreachable at probe time (treated as disallow; retry later) | Australia Defence, Poland MON and Agencja Uzbrojenia (gov.pl), Norway FMA, Italy Difesa, South Africa DoD, UAE EDGE, Saudi GAMA, Portugal, India DRDO, Thailand, Egypt |
| HTTP 403 / bot protection (not worked around) | India PIB and MoD, Norway MoD, Finland, Turkey MSB, Israel, Ireland, Lithuania, Greece, Pakistan, Philippines, Chile army, NSPA |
| Reachable, but no RSS/Atom feed found | France Armées/DGA, Germany BMVg/Bundeswehr (feed URL returns an empty document), Netherlands, Sweden, Spain, Japan, Korea DAPA, Ukraine, New Zealand, Denmark, Switzerland, Belgium, Austria, NATO, EDA, EU DG DEFIS, Canada DND (API returned no items) |
| Feed works but stale | Latvia MoD (newest item February 2026) |

These are gaps, not conclusions: several may be reachable by a different feed URL or by an official API found on a second pass (5C-2), and robots-unreachable sites are retried.

## Phase 5C-2a: discovery channels and probes (2026-11-17)
Beyond RSS, three permitted channels are probed for every candidate site in `backend/gdi/candidates.yaml` (157 candidates in 50+ countries and 7 regions: ministries, defence-procurement bodies, company newsrooms, regional defence press). A probe is read-only and records its result in `source_probes` whether or not a channel is found:

1. **robots.txt first** (RFC 9309; `Crawl-delay` honoured, capped at 30 s). Unreachable or 5xx robots.txt means no request is made to the site itself and the site is queued for retry with 1/2/4/7/14-day backoff (re-probed by the worker, 3 per cycle).
2. **Feeds**: declared guesses, then `<link rel=alternate>` autodiscovery on the home page.
3. **Sitemaps**: declared, listed in robots.txt, or `/sitemap.xml`; indexes are followed (newest two children), `.xml.gz` supported, inflation capped (bomb guard), only same-host URLs kept, DTD/entity declarations rejected.
4. **Announcement list pages** with a declarative selector spec (`item`, `link`, `title`, `date`, `date_formats` with multilingual month names, `excerpt`, `url_prefix`): no JavaScript, forms or login. A page whose selectors match nothing is a failure (`no items matched`), never "no news". A list without parseable dates is not adopted.

Nothing is worked around: a 401/403/429 ends the probe for that site (`bot protection or authentication; not circumvented`), and a robots disallow is final. A probe decision of **adopt** only means a permitted channel with dated items exists; adoption into `sources.yaml` is a separate step (URL filter, spot check). The full per-candidate result, including every non-adoption reason, is in [SOURCES_5C2_PROBES.md](SOURCES_5C2_PROBES.md) (regenerate with `scripts/probe_report.py`; live view at `GET /api/coverage/probes`).

Registry fields added: `tier` (1 official record, 2 official announcement, 3 company, 4 trade/regional press), `class`, `cadence_h`, `spec` (channel spec), `terms_url`, `state_media`, `disabled`. Defaults: official API = tier 1, official feed = tier 2, journalism = tier 4.

**Fixed in this stage:** re-seeding had set `enabled=false` for every `api` source, so TED, UK Find a Tender, AusTender and SIPRI were silently skipped (`skipped: source disabled`) after the 5C-1 deployment. The registry now decides activity; a regression test covers it.

## Phase 5C-2b: national procurement APIs and official sitemaps/feeds (2026-11-17)
**Adopted (procurement, tier 1, evidence class `government`):**
| Source | Country | Language | Channel and filter | Status mapping |
|---|---|---|---|---|
| `pncp_br` PNCP | BR | pt | public API, no key; buyers selected by official CNPJ (Comando do Exército, da Marinha, da Aeronáutica); contracts and tenders of BRL 5 M or more (volume control) | contract record = `confirmed`; tender = `anticipated` |
| `secop_co` SECOP II | CO | es | datos.gov.co Socrata API, no key; publisher sector `defensa` AND the buyer reads as a defence body (the National Police, health, protection and housing bodies in that sector are excluded); COP 1 bn or more | contract record = `confirmed` |

Live first run: Brazil 86 events (21 contracts, 65 tenders; 21-day backfill took 7.7 min once, routine 4-day runs about 1 minute), Colombia 11 contracts. Original-language titles and amounts are kept; the identifier (PNCP control number, SECOP contract id) is the event's `external_id` and dedupe key. A first Colombia run admitted 29 events including police logistics and protection-unit contracts, because the publisher's `defensa` sector includes them; the rule was tightened and those 29 rows (created minutes earlier, never surfaced) were removed. Known limit: "defence body" is a buyer test, so administrative purchases by armed-forces buyers (furniture, catering) are included until relevance v2 (5C-2f) adds a support/equipment scope.

**Adopted (official announcements, tier 2, original language kept):** Austria BMLV (de, RSS), Chile Ministry of Defence (es, RSS), Croatia MORH (hr, RSS), Uganda UPDF (en, RSS), Belgian Defence (nl, sitemap, `/nl/news/`), Danish FMI (da, sitemap, `/da/nyheder/`), Netherlands Defensie (nl, sitemap, `/nieuws/`). Sitemap entries get a head-metadata fetch for title and publication time (the page's own `article:published_time` is preferred over sitemap `lastmod`); undated entries are skipped, never stamped with "now". **Registered but inactive:** `sa_gami` (Saudi GAMI, Arabic sitemap): Arabic is a wave-2 language and stays off until the evaluation in 5C-2e.

**Evaluated and not adopted:**
* France BOAMP (open data API works): defence buyers publish through the Official Journal of the EU, which TED already carries; the national-only remainder is civil or social (no defence value), so it is not adopted.
* CanadaBuys: portal answers HTTP 403 to automated clients; open-data CSV paths could not be verified. Not circumvented; stays link-only (a coverage gap).
* Argentina, Uruguay and France-wide government sitemaps: they list all of government under a news prefix, with no defence-only section. Not adopted until relevance v2 can filter a general feed. Romania MApN, Estonia, Spain Defensa: sitemap has no news section or no dated news URLs.

**Operational fix:** the market feed runner marked a feed "done" even when it was skipped (`source disabled`), blocking it for six hours. It no longer does; TED, UK FTS and AusTender were run immediately after the seed fix (TED +11 events).

## Phase 5C-2c: announcement list pages and company newsrooms (2026-11-17)
* **html-list** connector live with its first source: `pl_mon` (Polish Ministry of National Defence, gov.pl home-page news block; selectors in the registry, server-rendered, robots.txt permits). It yields only the 4 latest items per fetch (the page's block), so freshness is good but volume is small. A real page sample is a test fixture; a page whose selectors stop matching shows as a failing feed (`no items matched`), not as "no news". Eleven further ministry list pages were examined (probe reasons in SOURCES_5C2_PROBES.md): they are JavaScript-rendered, blocked (403) or have no dated list, so no selector was written for them.
* **Company newsrooms** (kind `company`, class `company`, tier 3, sitemap channel, `/news`-type URL filter): Embraer (BR), RUAG (CH, de), Elbit (IL), Kongsberg (NO), Naval Group (FR, fr), Roketsan (TR, tr), Saab (SE), Rheinmetall (DE, de), Airbus (multinational). Embraer and Airbus use the general-interest filter (mostly civil news). Headline, snippet and link only; company items never count towards a country's official coverage and can support at most `announced` (property test over the whole registry: no non-official class can reach `confirmed`; a `confirmed` request from company evidence is stored as `announced`). Not adopted: Hyundai Rotem, KHI, Leonardo, ST Engineering (undated sitemap entries or no news prefix), MHI (sitemap above the size cap), Babcock, MBDA, Nammo, Aselsan, Hensoldt, Thales (no usable channel; reasons in the probe table).
* Schema: `sources.kind` now allows `company` (migration `f2c4d6e8a102`).

## Phase 5C-2d: regional and multilingual press, language gate, provenance (2026-11-17)
**Adopted regional/multilingual defence press (tier 4; headline, feed snippet and link only; original language kept):** Analisi Difesa (it), hartpunkt (de), Infodefensa (es), OPEX360 (fr), Savunma Sanayist (tr), Defence Turkey (en), DefenceStar (IN, en), Eurasian Times (en, relevance filter on), The Kyiv Independent (en, relevance filter on: 8 of 15 items in the first run were not defence). Zona Militar, defenceWeb, idrw and Military Africa were already registered. Press carries a publisher country (`spec.pub_country`) shown in the country panel and in `/api/coverage` as `press_by_country`; it is **not** counted as an official source for the country. Not adopted from the probes: `za_armscor` (the autodiscovered feed is a comments feed), Defence24 (indexes of 150+ child sitemaps, no news prefix), Hindustan-type general outlets and all state-media candidates (reasons in SOURCES_5C2_PROBES.md); state media, when adopted later, carry `state_media: true` and are capped at `reported`.

**Language waves.** Wave 1 (active): en, es, fr, de, pt, it, pl, tr, sv, no, fi, nl, ko, ja. Wave 2 (registered but inactive until evaluated): ru, uk, ar, zh, fa, hi, id, he. Activation is a setting (`languages.active_wave2`) written together with the evaluation that justified it (`ingest/lang_gate.py`); a source whose language is gated is skipped at ingestion and shown as `inactive` in coverage, and stored items are never removed. Because Indonesian is wave 2, the 5C-1 feed `id_kemhan` is now inactive until Indonesian passes. Other languages already adopted in 5C-1/5C-2 (hu, hr, da, ro) are "original-only": stored and shown in the original language with no translation or relevance claims. The detector (`market/lang.py`) now covers all wave languages by script (Hangul, kana, Han, Cyrillic incl. Ukrainian letters, Arabic vs Persian letters, Devanagari, Hebrew) and by stop-word profiles for Latin-script languages; it is a heuristic (it abstains rather than guesses; Danish/Norwegian are often undetected) and is measured on a labelled sample in 5C-2f. The stored article language is the detected one only when confidence is at least 0.65, otherwise the declared source language.

**Provenance.** Every stored item has an `article_provenance` row: source key, channel, HTTP status and robots state at fetch, licence, terms URL, a SHA-256 of the stored original text, its language, the registry's declared language and the detector's confidence. Existing articles were backfilled (robots state `unknown`, HTTP status empty: that history was not recorded). Nothing original is overwritten; translations and summaries are derived and regenerable (5C-2e).

## Phase 5C-2e: translation and extraction (2026-11-17)
No new sources. Translation covers only active languages (wave 1 plus any wave-2 language activated with evidence). Extraction is rules-first; model proposals are verbatim-verified. Translation/extraction accuracy figures are reported in docs/PHASE5C2_REPORT.md (model-only labels are reported separately from human-verified labels).

## Phase 5C-2f: relevance v2, lifecycle links (2026-11-17)
No new sources. Wave-2 languages stay **inactive**: only Indonesian has stored items (12) and its evaluation slice is too small and below the 0.80 precision bar, so none was activated. Evaluation files are in `docs/eval/` (sample, labels, results); the 100-item human-review package contains publisher excerpts and is not distributed in the public edition. All labels are model-assisted and not human-verified.
