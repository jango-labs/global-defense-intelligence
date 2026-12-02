# Visual & usability refinement — 2026-11-13

Scope: presentation and briefing only. **No changes** to the ingestion pipeline, source adapters, database schema or production
gateway. Briefing sections are stored as JSON, so format v2 needed no migration; v1 briefings still render.

## 1. Cinematic desktop
* **Layout-aware globe.** The app computes the free area between the feed, country panel, header and metrics bar and passes it to
  the globe, which continuously eases its centre and scale into that area (halo included). Opening or closing the panel re-fits it
  smoothly; the user's own zoom is respected until a double-click reset. Measured: idle diameter 669 px of a 941 px viewport;
  with the panel open the globe spans 432–1101 px while the feed ends at 350 and the panel starts at 1182 (no overlap).
* **Atmosphere.** Two restrained additive shells (a tight limb at 1.12 R and a wide faint haze at 1.38 R), day side cooler and
  night side deeper violet. No bloom pass.
* **Silhouettes** slightly more visible (opacity ~0.4–0.55, thin edge highlight), still behind all content.
* **Metrics bar and hints** follow the globe's centre. The bar compacts when the panel is open.

## 2. Country intelligence panel
* Domain selectors: icon tile, label and count stack; a clear active state with an indicator; empty domains dimmed with a dash.
* Article cards: source and time line, headline, labelled summary (*AI summary* / *Publisher excerpt*), domain and country tags,
  *Read at source*. Every card has visual weight: the publisher's image where its feed supplies one (about half of stored articles,
  per the existing licensing rule), otherwise a designed domain-tinted placeholder with the source monogram. No stock or invented imagery.
* *More News* now sits at the end of the scrolling list, so it can never cover an article (checked in the browser).

## 3. Daily briefing (format v2)
* Related reports are clustered into developments (specific shared contractor/program/platform plus headline overlap, or
  cross-outlet headline overlap). Each development is synthesized into an English title and a 2–3 sentence summary.
* **Translation.** Non-English reporting (Zona Militar, Spanish) is translated, and the original headline is shown beside it.
  If the translation fails validation, the original is kept with a "translation unavailable" note.
* **Traceability.** Every development lists its sources and citation links. Model text is validated against the cited reports:
  no new numbers or names, Title Case aware, and a country named in a title must appear in the cited reports. Otherwise the
  publisher's own words are used, with attribution.
* **Sections.** (1) executive summary, 5–10 developments; (2) regions; (3) Air, Land, Sea, Space, Cyber & AI;
  (4) contracts & procurement, plus industry & budgets; (5) strategic implications, emerging trends and inferred procurement signals.
* **Labels.** *Reported* and *Confirmed* (fact) are visually distinct from *Analysis* (interpretation) and *Inferred* (possible, not announced).
* New executive layout in the app (masthead, label legend, section navigation, numbered developments) and a matching print/PDF layout.

## 4. Mobile & tablet
* Phones: a bottom sheet with a grab handle (drag down to close, drag up or tap to expand), contained scrolling, 66×80 px domain
  targets, and the globe sized so the selected country sits in the visible strip above the sheet. Header controls stay reachable.
* Tablet: the country panel is opaque, the globe re-fits to the left area, the legend collapses to a compact pill, and the
  mouse-only hints are hidden on touch layouts.

## 5. Validation
| Check | Result |
|---|---|
| Backend tests (`backend/tests`, gdi_test DB, models mocked) | **61 passed**, including new tests for clustering, grounded vs invented synthesis, translation kept and failed, analysis labelling |
| Browser suite (`scripts/e2e.mjs`, Chromium on the M4 GPU) | **62/62 passed**: desktop 1672×941, 1280×800, tablet 1024×1366 (touch), phone 390×844 (touch), reduced motion, hidden tab, no-WebGL |
| New checks | globe never runs under the feed or panel; globe dominant at idle; More News never covers content; 5 briefing sections; every development cited; analysis labelled apart; phone sheet scroll and expand; 44 px touch targets; header reachable with the sheet open |
| Performance / accessibility | 61 fps, 54 MB JS heap, axe: no serious/critical violations, no console errors, no horizontal scroll |
| Type check | `tsc --noEmit` clean |
| Live briefing 2026-11-13 | 10 executive developments, 42 cited reports, 31 synthesized / 8 publisher-text fallbacks, 2 implications, 3 trends; ~5 min on qwen3.5:9b |

Screenshots (`docs/screenshots/refined/`): `desktop-idle`, `desktop-country-selected`, `desktop-country-domain`, `desktop-briefing`,
`desktop-search`, `tablet-idle`, `tablet-selected`, `mobile-idle`, `mobile-selected`, plus `fallback-2d`.

Defects found and fixed during this pass: the globe fit was clamped by the zoom-out limit on tall viewports (tablet overlap);
the search icon overlapped the input text (unlayered `.ctl` padding overrode Tailwind); briefing clustering merged two separate Royal Navy
stories via the generic "Royal Navy" entity (now only contractor, program or platform entities link stories).

## Known limitations
* The local 9B model writes 2–3 implications per day; about 20% of developments fall back to publisher text after validation.
  A Claude key in `~/GDIState/gdi.env` would raise both (optional, paid).
* A non-English report and its English counterparts are clustered only when they share a specific entity, so the same story can
  appear once in each language.
* Publisher images are shown only where feeds supply them; the rest use placeholders by design.
