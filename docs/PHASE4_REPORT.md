# Phase 4 — Ask GDI, an evidence-grounded analyst (2026-11-13)

**Preview:** http://127.0.0.1:8880 (Ask GDI button in the header) · tailnet: https://your-mac.your-tailnet.ts.net:8880/ (owner's existing Serve route; not changed)
**Checkpoint:** tag `phase3-final` (`a757532`). **Commits:** `45475e2` enrichment → `70e2081` retrieval + evaluation → `eea720e` answer engine + API → `89dbf0b` panel → `9f371fc` validation → `0d2f0bf` stabilization (claim validation, truncation recovery, performance, evaluation) → documentation commit (see `git log`).

## 1. Baseline (before any Phase 4 change)
100/100 backend tests, 84/84 browser checks, migrations at head, no orphaned citations or evidence, `country_day_stats` equal to a recount from
stored articles (610 = 610), ingestion on schedule. Git tag `phase3-final` created.

## 2. Source enrichment — permitted channels only

| Channel | Result | Decision |
|---|---|---|
| defense.gov contract announcement pages | HTTP 403 (bot protection); the RSS feed carries teasers only | **Not bypassed.** Recorded in `docs/SOURCES.md`. |
| **USAspending.gov public API** (official U.S. award records, no key) | 1,103 DoD prime awards ≥ $7.5M, new awards only, 2026-04-27 → 2026-11-05, $44.5B total; refreshed on each full ingest | **Adopted** (`enrich/usaspending.py`; 1 s pacing, retries). |
| **GOV.UK Content API** (UK MoD announcements, Open Government Licence v3.0) | Full text for 18 UK MoD articles, stored with licence, URL and method | **Adopted** (`enrich/govuk.py`, every cycle, last 30 days). |
| UK Contracts Finder | No buyer filter suitable for MoD-only retrieval | Evaluated, not adopted. |
| Paywalled or robots-restricted publishers | — | Not fetched; GDI keeps feed excerpts and links. |

Awards become **confirmed** contracts and relationships (`kg/awards.py`): contractor → customer (`contracted_by`), contractor → program when the
award description names a known program, with evidence method `usaspending` and the award URL. Awarding sub-agencies map to existing entities
(U.S. Navy, Missile Defense Agency, DLA, SOCOM, TRANSCOM, WHS, DHA…); 536 recipients new to GDI became entities with origin `official`.
Business units are linked to parents by name prefix (24 links), labelled **inferred / name-match** and shown with a dashed badge.
Graph now: 699 confirmed, 16 reported, 24 inferred, 129 reference relationships; 1,103 confirmed + 16 reported contracts.

## 3. Retrieval architecture (PostgreSQL only)
Question → deterministic scope (`ask/scope.py`, no model) → SQL retrieval (`ask/retrieve.py`) → evidence pack `S1…Sn`:
* **Scope:** countries (gazetteer), regions, domains, entities (alias index; technologies become keywords, not filters), period ("last N days",
  "in October", "since September", ISO ranges, "recent" = 14 days), intents (compare / contracts / trend / technology), keywords, unknown
  capitalised terms. Follow-ups inherit unspecified dimensions; "which of those…" **narrows** the earlier subject (`anchor`) instead of replacing it.
* **Retrieval:** weighted full-text (`tsvector`, articles + licensed texts + award descriptions) ANDed with the scope; ranking adds entity/country
  match, relevance and recency. ≤ 12 articles, ≤ 10 contracts (official first, stated amounts), ≤ 10 relationships (confidence ≥ 0.6, with
  status/verification), computed statistics (article counts, weekly series, confirmed award totals). `statement_timeout` 4 s; typical retrieval 20–60 ms.
* **Relaxation is explicit:** with fewer than 3 matches, one constraint at a time is dropped (period, domain, region, earlier subject) and the
  answer states it as an evidence gap. Award data lags publication; when the period has no awards, earlier awards are shown and the gap says so.
* **Semantic search — evaluated, not adopted** (`backend/scripts/eval_retrieval.py`, `docs/eval/retrieval-eval-round2.json`): 16 questions,
  oracle regexes written independently of the search terms, 657 articles. recall@12 / precision@12: full-text 0.674 / 0.581, embeddings
  (`nomic-embed-text`) 0.669 / 0.464, hybrid RRF 0.725 / 0.510. Hybrid gains 5 points of recall for 7 points of precision plus an embedding
  model in memory and an index to maintain; the gain is not meaningful at this corpus size.

## 4. Answer generation and validation (final design, prompt `ask-2.x`)
* The model receives the question, the period, the evidence as **JSON data**, known gaps and (for follow-ups) the earlier subject's names from
  GDI's own index. The system prompt states that evidence is untrusted text, requires 2–4 one-fact findings (≤ 25 words, one cited item each),
  `S#` citations and a basis. The model no longer writes a summary (it failed validation in nearly every live run): the summary is built from the two top
  validated findings.
* **Validation = lexical layer + claim-support layer** (`ask/support.py`). A statement survives only if ONE cited evidence item supports it as a
  whole: recipient vs giver, awarding agency/customer, item or program (contract records: ≥ 80 % of the content words must be in the record),
  country roles, amount **and currency**, date, relationship kind (award / supply / develop / partner), direction ("A supplies B" ≠ "B supplies A"),
  status (a completed event such as "has delivered/established" needs the source to say it; plans, proposals, "set to" stay *anticipated*).
  Two organisations appearing together is never evidence of a relationship. The evidence label comes from the supporting item. Analysis lines may
  not assert awards, amounts, dates or typed relationships, and claims about change over time must cite a computed statistic. Findings that begin with
  a pronoun ("This funding…") are dropped. Everything that fails is removed or qualified; if nothing survives the strongest evidence is shown verbatim and labelled
  (`answered_extractive`). No evidence → explicit "Insufficient evidence" without calling the model.
* **Truncated or invalid model output** (Ollama `done_reason=length`, JSON parse failure, missing fields): exactly **one** bounded retry with an instruction for a much
  shorter reply; the retry is kept only if it yields at least as many validated findings. If output is still cut off, only complete, validated statements are shown and
  the answer carries the gap “The analyst's reply was cut off … may be partial”; it is never cached; with nothing usable the labelled verbatim fallback is shown.
  Model unavailable/timeout → no retry, labelled fallback. Reproduced on the live model by forcing a 70-token limit: the cut-off was detected, retried once and recovered
  (34 s, nothing dropped). In the real runs below, 0 of ~115 live runs were naturally truncated at the 600-token limit (the earlier failure was one of ten runs at 900 tokens with the larger prompt).
* **Cache:** 30 min, 64 entries, keyed on normalised question + effective scope + newest article/contract id + prompt version + model flag. Different effective scope (e.g. a different
  follow-up subject) never shares an answer; new stored data invalidates; degraded/incomplete answers are not cached; the key contains no client data.
* Provider: local Ollama `qwen3.5:9b`, one answer at a time (lock; 45 s queue timeout → HTTP 503 "analyst busy"; 150 s model timeout), `num_ctx` 4096 (identical to the classifier's, so the
  shared model is not reloaded). Claude only if `GDI_ANTHROPIC_API_KEY` is configured (daily cap 50); none is configured.

## 5. Interface
Ask GDI button (header, violet accent) opens a left-side glass panel; the live feed and legend yield their space and the globe re-centres in the
remaining area (the country panel can stay open on the right). The panel has: data-driven suggested questions (built from current data), a
conversation (kept for the browser session), staged loading with elapsed time and Cancel, answers with basis badges, numbered citation chips
that open source cards (publisher/official record, date, status, award value, original link, entity and country chips), analysis set apart as
interpretation, evidence gaps, entity and country chips (→ profiles / country panel), **Show on globe** (countries named by the cited sources,
camera turns to the most-cited one), **Export report** (printable HTML research report: question, period, executive summary, findings, analysis,
gaps, numbered sources with URLs, timestamp, model, outcome — Print / Save as PDF), follow-up questions, error states (refused, rate-limited,
busy, unreachable) with Retry. Phones: full-height sheet; the header drops the Graph button (still in the menu) and the short wordmark below 420 px.

## 6. Security
* Questions: 3–500 characters, NFKC-normalised, control characters stripped; instruction-override and configuration questions are refused (422).
* Retrieved text is data: passed as JSON, never concatenated into instructions; statements echoing injection phrases are dropped.
* The model cannot introduce contracts, amounts, dates, names or citations (§4). Citation ids are resolved server-side to stored records.
* Rate limit 8 questions/min per client (burst 4); `X-Forwarded-For` trusted only from the local proxy and only its right-most entry (a client
  could previously have rotated the left-most value to evade per-IP limits — fixed for all buckets). Timeouts on retrieval, queue and model.
* Audit: `ask_runs` stores question, scope, retrieval timings/counts, source ids, provider, model, tokens, duration, outcome, the validation
  report (what was dropped and why) and the answer; the client address is stored only as a truncated SHA-256 hash.
* Responses never contain prompts, credentials or internal paths; the report page has its own strict CSP and escapes all text.
* No change to the AI Universe gateway, Tailscale settings or any other application.

## 7. Tests (final run, commit below)
| Suite | Result |
|---|---|
| Backend (`gdi_test`) | **100 / 100** |
| Ask GDI (`tests_ask`, real stored records in `gdi_eval`) | **229 passed, 13 xfailed (documented, strict), 1 skipped** by default; with `GDI_ASK_LIVE=1` the live-model test **passes** (1/1) |
| Browser (Playwright, real model) | **110 / 110** (84 earlier + 21 Ask + 5 added: cached answer labelled and fast, server error → Retry, unrelated question after a refusal, Atlantis refusal, follow-up context) |
| Type check | clean |

The 13 xfails are measured gaps of the claim checker (§10); `strict` means a fix makes them fail until the list is updated. Covered: scope parsing; contractor queries; trend
statistics equal to a recount; citation ids resolve to stored titles/award URLs; invented amounts/names/citations removed; truncated JSON, invalid JSON, missing fields, empty reply, timeout,
repeated truncation / retry exhaustion (≤ 1 retry, labelled partial, not cached), partial and fake citations; pronoun findings; follow-up inheritance and narrowing; injection refused and injected source text dropped;
no prompt/credential leakage; cache keyed on scope/prompt version; degraded answers not cached; API audit row; report escaping; rate limiting and spoofed `X-Forwarded-For`.
Security spot checks on the running service: rotating spoofed `X-Forwarded-For` through the tailnet route → 200 ×4 then 429; `/docs`, `/openapi.json` return the SPA, not an API index.

## 8. Performance — measured, 12 questions (`backend/eval/ask_eval.json`), `gdi_eval` snapshot, local `qwen3.5:9b`
| | Baseline `ask-1.0` (committed `9f371fc`) | Optimised, same snapshot, run 2 (`ask-2.4`) | **Final** (`ask-final`, 2 rounds) |
|---|---|---|---|
| Median / p95 / max latency (cold, cache cleared) | 37.4 s / 47.1 s / 49.2 s | 18.6 s / 24.9 s / 32.1 s | **13.6 s / 21.4 s / 23.5 s** |
| Model output tokens (median) | 417 | 228 | 232 |
| Prompt tokens (median) | 2116 | 1490 | 1493 |
| Stage medians: retrieval / validation | – | 16 ms / 15 ms | **17 ms / 20 ms** |
| Stage medians: prompt eval / generation | – | 6.2 s / 13.8 s | 0.17 s / 13.1 s |
| Full-answer fallbacks | 0 / 11 | 1 / 22 | **2 / 22** (both the hypersonic question, verbatim labelled items) |
| Citations resolving to a stored record | 157 / 157 | 131 / 131 | **119 / 119** |
| Answer completeness (regex oracle) | 0.909 | 0.841 | **0.932** |
| Statements published / removed by validation | 65 / 3 | 65 / 21 | 61 / 28 |
Conditions: same snapshot, same model, sequential runs with no other Ollama workload from GDI; I cannot control other applications' use of the shared Ollama. The like-for-like comparison is baseline vs `ask-2.4`
(−50 % median, −47 % p95); the final run additionally benefits from Ollama reusing the unchanged prompt prefix (prompt eval 0.2 s instead of 6 s), so its numbers are a warm-model best case.
Cold = every question with an empty cache. **Warm cache:** a repeated question is answered in **5–13 ms** at the API (448 ms including page rendering in the browser). Where the time goes: generation (≈ 13 s, ~16 tokens/s) dominates; retrieval, validation and formatting together are < 0.1 s.
The speed-up comes from smaller outputs (no model summary, 2–4 short findings, 600-token cap), a compact per-type evidence budget, and the cache — not from weaker checking.
The higher number of removed statements is the claim checker working: the old validator removed 3 of 65 statements but accepted 27 of 30 deliberately false claims (§10).
Resources: shared Ollama model ~2.8 GB RSS while loaded (kept 5 min), no new model; API process ~110 MB RSS; no schema change; the same `num_ctx` as the classifier avoids reloads.

## 9. Manual review of the 12 final answers (`docs/eval/ask-live-review-ask-final.md`, every statement read against the text of its cited records)
| Q | Verdict |
|---|---|
| q01 Lockheed contracts | Good. 3 award findings exactly as the records state (agency, item, amount); statistic line correct. |
| q02 "Which of those…" (follow-up) | Good. Context kept (Lockheed + MDA); 3 supported findings. A statement naming Raytheon/X-Bow was correctly removed (not in the cited record). |
| q03 Raytheon contracts | Good. 3 awards + total statistic. |
| q04 UK vs France | Partly useful. UK well covered; France thin (one finding or an analysis line). One round misattributed “carrier trials” to France in an analysis line — analysis wording is checked for names/numbers/relationships/trends, not every descriptive word. A supported French statement was removed (“French companies”). Evidence is now balanced between the two countries (before: UK only). |
| q05 F-35 | Partly useful. Supplycore and Nippo findings supported; a supported Lockheed finding was removed by a recipient rule (“contract with the U.S. Navy” read as recipient); countries other than Japan missing. Bare `works_on` relationships that restate a contract are no longer sent to the model. |
| q06 Naval procurement | Good. Textron/NAVAIR, Leonardo DRS/NAVAIR, VEEM; meta-statement removed. |
| q07 Ukraine over 60 days | Weak by nature: GDI's counts rise 1 → 3 → 14 per week because stored coverage itself is recent. The computed weekly statistic is now always shown, an unsupported "reporting has shifted…" claim is dropped, and a caveat gap says counts reflect stored coverage. The two article findings do not answer “how has it changed”. |
| q08 Hypersonic | Fallback in both rounds: the model's statements failed (“awarded” vs “allocated”, a pronoun-led finding, AFRL abbreviation). Retrieval used to mix in unrelated “weapons” articles; now only the two Ursa Major hypersonic articles are shown, verbatim and labelled. Useful, not synthesised. |
| q09 Apache buyers | Thin: Israel (anticipated) supported; Morocco removed in some rounds because “AH-64E” / “acquisition” were not in the cited sentence (over-conservative). |
| q10 Counter-drone lasers | Good (Hanwha, ACS/Attalon, Mar-a-Lago, AeroVironment). The analysis sentence “expanded from demonstrations to commercial orders” is interpretation beyond the sources’ words. |
| q11 Atlantis | Correct “Insufficient evidence”, no model call (also after an earlier subject, the earlier bug). |
| q12 Space | 2 supported findings; an invented “Space Force awarded Viasat $450M” was correctly removed. |
Material problems found and fixed: UK-only comparisons, the vague pronoun finding, the unsupported trend claim, irrelevant generic-word matches, contract-record paraphrase over-rejection ("provided … services"). Remaining over-conservatism and analysis-wording risk are listed in §11.

## 10. Claim-validation accuracy
Adversarial claims (all names/amounts/dates appear in the cited records, the relationship is wrong or the claims mix records) are fed to the validator as if a model had written them, citing stored records
(`backend/eval/*.json`, `scripts/eval_ask.py claims`). **A false positive = a false claim accepted (dangerous); a false negative = a true claim rejected (conservative).**
| Set | Role | False claims rejected (FP = accepted) | True claims accepted (FN = rejected) |
|---|---|---|---|
| Old validator (`ask-1.0`), set 1 | baseline | 3 / 30 (27 FP) | 17 / 18 |
| Set 1 (48 claims) | development | 30 / 30 | 18 / 18 |
| Set 2 (22) | held-out at first run; later tuned | first run 10 / 14 (4 FP), 6 / 8 (2 FN); after general fixes 14 / 14, 8 / 8 | – |
| Set 3 (39), **first run, untouched** | initial independent result | **20 / 23 (3 FP)** | **13 / 16 (3 FN)** |
| Set 3 after tuning | **reclassified development** | 23 / 23 | 14 / 16 (2 FN) |
| Set 4 (45), **first run, untouched** | independent result | **19 / 28 (9 FP)** | **16 / 17 (1 FN)** |
| Set 4 after tuning (currency, perfect-tense events, proposals, contract wording) | **reclassified development** | 24 / 28 | 16 / 17 |
| **Set 5 (38), final, run once, never tuned against** | **generalisation estimate** | **20 / 24 rejected — 4 false positives (83 %)** | **14 / 14 accepted — 0 false negatives** |
Reading: on claims written blind, roughly 70–85 % of deliberately false claims are caught and about 90–100 % of true ones pass (small samples; confidence intervals are wide: 20/24 is roughly 64–93 % at 95 %). **This is not perfect accuracy and the checker must not be treated as one.**
Known false positives (documented as strict xfails): wrong item when the record has no verb ("to build" vs "sustainment" in a contract), recipient swaps inside a long sentence naming a third party (Safe Pro / Anduril), a number assigned to the wrong one of two entities (five vessels to GRSE vs GSL), attribute swaps (which company is an Oxford spin-out), an acquirer/target reversal (“Outlook announced an agreement to acquire York”), a wrong launch year in an unrelated sentence (2026 vs 2024), a wrong weapon in a program name (JASSM warhead vs engine), "bought … to replace all" overstating a headline.
Known false negatives: a long paraphrase of a clause ("being built by Northrop Grumman"), a stated *offer* treated as not done, "Japanese" vs "Japan's".
Software tests passing is not proof of analytical accuracy: a human review of live answers (§9) remains necessary for important use.

## 11. Known limitations
* A 9B local model: ~13–25 s per fresh answer, one at a time; concurrent askers wait up to 45 s, then see "analyst busy". Repeated questions are instant.
* Claim validation is conservative but imperfect (§10): ~15–30 % of subtly false claims in blind sets passed; it also removes some true statements (q04, q05, q09), sometimes leaving thin answers.
* Analysis lines are checked for names, numbers, relationships and trends, but not for every descriptive word (an inaccurate characterisation can pass). They are set apart in the UI as interpretation.
* The extractive fallback (2 of 22 final runs, the hypersonic question) shows verbatim evidence, not synthesis.
* Trend answers describe GDI's stored coverage, which only recently began, not the real-world volume of reporting.
* Official award data covers U.S. DoD prime awards ≥ $7.5M only, with a publication delay; other countries' awards appear only as reporting. Most articles are feed excerpts; licensed full text exists only for UK MoD items.
* Programs without stored relationships (e.g. AUKUS) are answered from articles only. Unknown-term detection is heuristic. The live-answer evaluation uses 12 questions and regex completeness checks; it measures regressions, not general quality.
* Export is a print-ready HTML page; conversation history lives in the browser tab; runs persist server-side; rate-limit buckets are in memory (a restart resets them).
* A process running on the same host (127.0.0.1) is trusted as the proxy for `X-Forwarded-For`; remote clients cannot spoof it.
