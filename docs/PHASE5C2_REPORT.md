# Phase 5C-2 report: broader official discovery, regional press, multilingual evidence (2026-11-17)

## Commits
| Stage | Commit |
|---|---|
| 5C-2a registry, probes, yield | `84c3d63` |
| 5C-2b national procurement APIs, sitemaps | `aa4d785` |
| 5C-2c announcement lists, company newsrooms | `1214b5f` |
| 5C-2d multilingual press, language gate, provenance | `f83f67b` |
| 5C-2e translation, verified extraction | `8e96e80` |
| 5C-2f relevance v2, soft reclassify, lifecycle links, evaluation | `44ce9ad` |
| validation: fetch concurrency 2 | `44f9bd0` |

## Coverage (live, 2026-11-17)
74 automated sources (plan: at least 40), 39 countries with an adopted source (plan: at least 30), 5 regions (Europe/NATO 29 countries, Latin America 4, Africa 3, Asia-Pacific 2, North America 1). U.S. share of automated sources 9.5% (plan: below 25%); U.S. share of items in 30 days 36.6%, reported openly. 71 sources fresh, 3 quiet, 2 inactive (language-gated or disabled), 16 link-only (never fetched). Languages across sources: en 52, es 5, de 4, pt/nl/fr/tr 2 each, hr/pl/it/da/hu 1 each. Probe record: 157 candidates, 70 adopt / 22 retry / 65 reject at first sweep; every non-adoption with its reason is in `docs/SOURCES_5C2_PROBES.md`. Gaps remain: Middle East, Central and South-East Asia have few or no lawful machine-readable sources (reported, not filled).
Rejected examples: BOAMP (defence buyers publish through TED), CanadaBuys (HTTP 403, not circumvented), government-wide sitemaps with no defence-only prefix.

## Language coverage and wave 2
Wave 1 active. Wave 2 (ru, uk, ar, zh, fa, hi, id, he) **not activated**: only Indonesian has stored items (12) and its evaluation slice is small and below the 0.80 precision bar; the others have no stored items to evaluate. Gated sources show as `inactive`.

## Relevance v2 evaluation (model-labelled, NOT human-verified)
400 items, 38 countries, 13 languages; split by hash into 269 dev and 131 held-out. Labels were written by Claude (a different model family from the local qwen3.5 tiebreak) and 154 items are flagged ambiguous. They are **not independently validated**; human-verified figures wait for the 100-item review. The lexicon was tuned on the dev split only; the held-out split was evaluated once afterwards and not tuned against.
| | n | precision | recall | tp/fp/fn |
|---|---|---|---|---|
| held-out, rules + model tiebreak | 131 | **0.890** | **0.947** | 89/11/5 |
| held-out, rules only | 131 | 0.897 | 0.830 | 78/9/16 |
| held-out, unambiguous items only | 84 | 0.973 | 0.986 | 73/2/1 |
| dev, rules + model | 269 | 0.908 | 0.859 | 177/18/29 |
Held-out by language (precision/recall, n): en 1.00/0.97 (41), es 1.00/0.92 (18), pt 0.80/0.80 (19), de 0.64/1.00 (18), fr 1.00/0.86 (7), hu 0.67/1.00 (5), da 0.80/1.00 (5), hr 0.33/1.00 (4), tr, nl, it, pl, id 1.00 (2-4 each).
**Unmet thresholds:** overall held-out precision 0.890 is under the 0.90 target; slices de, hr, hu, da and pt are below 0.80 precision or too small to judge, so they are shown as `signal`, not passed. Cause: false positives are mostly ceremonial/community items from ministry sites that mention armed forces (labelled not relevant, but ambiguous by nature). Per-language samples are small (most n<20). Files: `docs/eval/relevance_*.json`, `relevance_labels.json`, `relevance_sample.jsonl`; API: `/api/coverage/pipeline`.

## Human-review package
The human-review package (not distributed in the public edition because it contains publisher excerpts): 100 items (88 non-English, 87 with a machine translation), prioritised by ambiguity, rule disagreement, high-impact terms and language. Each row carries the original text, proposed label, rules decision and why it is in the package. Proposed labels and translations are marked **model-assisted, unverified**; `reviewer_label` is blank for you.

## Translation and extraction
Local Ollama only, lazy, 20 per cycle, yields to Ask GDI (stops when an Ask run is under 90 s old). In the measured cycle 18 of 20 candidates were stored and 2 rejected by validation (numbers not in the original). Validation, not a human, is the only integrity check so far: **translation accuracy is not measured against a human reference**. Extraction is rules first; model proposals survive only if found verbatim in the original and amounts are always re-parsed by rules; covered by unit tests (hallucinated parties and amounts, injection text), with no accuracy figure on a labelled set.

## Lifecycle linking
Live: 55 verified links (17 procedures) created only through a shared `procedure_ref` (TED procedure-identifier backfilled for 252 of 260 notices, UK ocid, AusTender number minus the amendment suffix, PNCP compra number, SECOP process) and 9 unverified `possible_link` suggestions. The database enforces the rule (a verified link must carry an identifier; `possible_link` must be unverified) and tests show suggestions change no status, evidence or count. Procurement reclassification is now soft: 0 changes on the live dry run (432 events checked), and excluded events keep history.

## Audits (live)
Provenance: 2,199 of 2,199 articles have a provenance row, 0 hash mismatches, 0 language mismatches (1,951 backfilled rows carry robots state `unknown`, 100 `unavailable-4xx`, 148 `allowed`). Translations: 0 stale. Evidence audit: 0 confirmed without official evidence, 0 events without evidence or history. Reliability tiers on enabled sources: tier 1 = 7, tier 2 = 25, tier 3 (company) = 9, tier 4 (press) = 34.

## Resource measurements (Mac Mini M4, one measured full cycle, nothing else running)
Cycle 290 s with 2 workers (budget 300 s; it is close, so no headroom for more sources without raising cadence), process peak RSS 112 MB (idle worker 107 MB, so the delta is within the +100 MB budget), database 45.5 MB to 47.4 MB (+1.8 MB for the cycle, +0.6 MB/day extrapolated is well under 20 MB/week; the first-time backfills are larger), ingest 28 feeds ok, 0 failed, 15 not modified, 714 items seen, 26 new, 79 filtered. Per-host interval 2 s and 2 MB cap unchanged; Crawl-delay honoured (cap 30 s); 401/403/429 never worked around; robots retry queue backoff 1/2/4/7/14 days. A separate 50-source simulation was not run; capacity is bounded by the 290 s measurement, which is the limiting finding.

## Regression results
Backend 262 tests passing. Frontend vitest 6/6. Browser suite 183/183 (including trusted-device Watchlist, tailnet route and globe layers). Security: trust tests pass inside the backend suite and in the browser suite.
Ask GDI (`tests_ask`, refreshed `gdi_eval` snapshot): **194 passed, 36 failed, 1 skipped, 12 xfailed**. The recorded Phase 4/5 baseline was 229 passed / 13 xfailed / 1 skipped, but those tests pin article ids in a snapshot of that date. Running the pre-5C-2 code (`b259158`) against the identical refreshed snapshot gives the **same 36 failures** (identical test ids, all `LookupError: ... not retrieved`), so they are data drift in the pinned snapshot, not introduced by 5C-2; `backend/gdi/ask` and `tests_ask` have no diff since the baseline. The exact 229/13/1 figure therefore cannot be reproduced without the original snapshot; the claim-validation code is unchanged.

## Known limitations and items for your review
1. Fill `reviewer_label` in the 100-item package; until then no relevance figure is human-validated.
2. Held-out precision 0.890 misses the 0.90 target; five language slices are `signal`.
3. Translation and extraction accuracy have no human-verified measurement.
4. Cycle time 290 s leaves almost no headroom under the 5-minute budget.
5. Middle East, Central/South-East Asia and most of Africa lack lawful machine-readable sources; U.S. dominates item volume (36.6%).
6. Ask snapshot drift: the pinned fixtures need re-baselining against a new snapshot (your decision whether to re-pin).
7. pncp_br and secop_co yield shows 0 in the article-based metric because they produce events, not articles.
