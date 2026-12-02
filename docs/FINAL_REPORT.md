# Final implementation report — 2026-11-12

**Local preview:** http://127.0.0.1:8880 · API docs http://127.0.0.1:8880/api/docs · code `~/GlobalDefenseIntel` · state `~/GDIState`

## Definition of done

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Real 3D globe renders and rotates smoothly | ✅ | e2e: WebGL output, idle rotation, 61 fps on M4 |
| 2 | Hover / select / centre / highlight | ✅ | e2e: tooltip "Algeria", rotation pause, panel opens, facing = 1.000, cyan/gold outlines |
| 3 | Colours reflect stored records | ✅ | e2e: 63/63 shader states match `/api/globe/status` |
| 4 | All five domains incl. Cyber & AI | ✅ | e2e: domain tiles with counts; DB: sea 154 · air 151 · land 85 · cyber_ai 46 · space 33 |
| 5 | Country + domain → real matching news | ✅ | e2e: Air filter returns only Air items; empty domain shows empty state |
| 6 | Links to original publications | ✅ | e2e: https links, `target=_blank rel=noopener noreferrer` |
| 7 | Multiple verified sources ingesting | ✅ | 32 sources have stored articles; 31/32 healthy at last check (Naval News: transient robots.txt 5xx, recovers next run) |
| 8 | Deduplication & classification | ✅ | unique canonical URL + (source, guid); 8 syndicated copies linked; 514 classified / 100 uncertain |
| 9 | Daily briefing from sourced information | ✅ | 2026-11-12 briefing: 31 citations, 4 validated model implications, every statement cited |
| 10 | Search & history | ✅ | Postgres FTS + facets + date presets; e2e "navy" 63 → 18 (today) |
| 11 | Survives source failures | ✅ | tests: outage/timeout/403/malformed isolated per feed; live: robots/5xx handled |
| 12 | Desktop / tablet / mobile usable | ✅ | e2e + screenshots in `docs/screenshots/final/`; no overlap, no horizontal scroll |
| 13 | Automated & browser tests pass | ✅ | 58/58 pytest · 52/52 browser checks · `tsc` clean · npm audit 0 · pip-audit 0 |
| 14 | Existing AI apps remain operational | ✅ | 3000, 8710 (/health), 8720, 8730, 8765, 8790, 8861, Ollama all respond; Postgres 5433/5440 accepting; Tailscale Serve unchanged (8 routes) |
| 15 | Local deployment documented | ✅ | launchd ×3, `scripts/install.sh`, `docs/OPERATIONS.md` |

## Data at report time

* **Real articles ingested:** 622 stored (614 canonical + 8 linked syndicated copies), 2026-09-23 → 2026-11-12 (feeds expose recent items only).
* **Countries with classified news:** 66 as primary country; 73 including headline mentions; 79 with any mention; 62 coloured on the globe for the last 7 days.
* **Regions (primary):** North America 236 · Europe & NATO 114 · Asia-Pacific 100 · Africa 26 · Middle East 23 · Latin America 13.
* **Entities extracted:** 123 distinct (contractors, agencies, services, programs, platforms, technologies, contract vehicles).
* **AI summaries:** 53 accepted (Ollama qwen3.5:9b). Most feeds provide one-sentence teasers; for those the labelled publisher excerpt is shown and no model call is made (≥280 chars required). Every model call is logged in `ai_runs` with its outcome.
* **Sources:** 33 fetched (34 feeds) — including official U.S. DoD (news + contract announcements), Army, Navy, Air Force, Space Force and UK MoD; regional: India (IDRW, ThePrint), Asia-Pacific (The Diplomat, ASPI, Asian Military Review), Africa (defenceWeb, Military Africa), Latin America (Zona Militar), Europe (ESD), Middle East (Breaking Defense ME). 15 evaluated as link-only (blocked, robots-disallowed, paywalled, no public feed, or — Defense World — excluded on credibility). Full table: `docs/SOURCES.md`.

## Tests

* `backend/tests` — **58 passed** (gdi_test database, mocked network and models): normalization, valid RSS/Atom, malformed feeds, duplicates, conflicting metadata, cross-feed copies, missing/future dates, timeouts, outages, 503 retry with backoff, 403 not retried, robots disallow, conditional GET, feed freshness; country/domain/multi-domain/Cyber & AI/Spanish classification, ambiguous names, invalid countries, multinational, contract typing, relevance transparency, uncertain status, prompt-injection resistance, structured-output validation, unsupported-claim rejection; briefing citation coverage, reporting window, window extension, model claims dropped, failed generation keeps previous; API filters, pagination, empty states, validation, admin auth, stale flag, print layout, security headers, rate limiting.
* `scripts/e2e.mjs` — **52/52** real-browser checks (Chromium on the M4 GPU) at 1672×941, 1280×800, 1024×1366 (touch), 390×844 (mobile, touch), reduced motion, hidden tab, and no-WebGL. axe: no serious/critical violations. JS heap 56 MB. Results: `docs/screenshots/final/e2e-results.json`.

## Resource use (measured)

API ~95 MB RSS, worker ~72 MB, PostgreSQL ~116 MB total across backends (64 MB shared_buffers); database 15 MB; state dir 83 MB;
built web app 3.3 MB (gzip: 80 KB app + 324 KB three.js). A full ingest of 34 feeds takes ~10 s network time; classification of 600 articles ~2 s;
briefing ~15–50 s (local model). System memory free dropped from 61 % to 39 % while the Ollama model was resident during AI work;
the shared Ollama service unloads it after 2 minutes.

## Notable defects found and fixed during validation

* Antimeridian-crossing polygons (e.g. Wrangel Island) filled a whole latitude band in the ID raster → Arctic Ocean picked as Russia. Fixed; build now fails on such rows.
* Insert counting used `rowcount` (unreliable for ORM inserts) → ingestion totals overstated "new". Fixed with `RETURNING`; covered by a test.
* Idle rotation only began 4.5 s after load; keyboard handler bound to a non-focusable element; feed/legend overlap at 1672×941; slow panel exit. Fixed.
* Ambiguous aliases (Santiago → Chile for an Argentine shipyard), "New Mexico", sentence splitting at "U.S.". Fixed.
* Defense World feed was 250 automated stock-holding notices — removed as non-credible.

## Known limitations

* **Feed depth.** Feeds carry only recent items and short excerpts; history accumulates from 2026-11-12 onward. Summaries are often the publisher's one-sentence teaser.
* **Local model quality.** qwen3.5:9b often returns malformed or ungrounded synthesis; validation drops those entries (briefing marked *partial* if nothing survives). Adding a Claude key (`GDI_ANTHROPIC_API_KEY` in `~/GDIState/gdi.env`) would improve the implications/signals sections — a paid API, so it is left for your decision.
* **Rule-based classification.** ~16 % of items are *uncertain* (weak signal or no country/domain); some domain-less policy items appear only under "all domains". Country detection favours English/Spanish.
* **robots.txt 4xx policy.** DoD/service sites return 403 for robots.txt; GDI follows RFC 9309 (no rules → allowed) and ingests their published RSS. If you prefer the stricter reading, set `GDI_ROBOTS_DENY_ON_4XX=true` (those official sources stop).
* **Coverage gaps.** No working public feeds for NATO, EDA, EU DG DEFIS, India PIB, Japan MoD, Gulf ministries; Janes/Shephard need licensed access.
* **Images.** Shown only where the feed supplies them (official U.S. sources, some publishers); others use domain icons.
* **No user authentication** on the read API; the service is loopback-only. Tailnet exposure is proposed, not applied (`docs/OPERATIONS.md`).
* **Night side** uses the sun position at page load (not continuously updated during a session).

## Git

Repository `~/GlobalDefenseIntel` (local only, no remote). Commits: Phase 1–2 globe (`bf5b6d2`), globe fixes (`3f9be1f`), full platform (see `git log`).
