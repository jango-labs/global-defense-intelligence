# Global Defense Intelligence (GDI)

**Public defense and security reporting, organised by country and domain on an interactive 3D globe — with a daily briefing and research answers in which every statement is cited and checked against its source.**

![operational: in active use](https://img.shields.io/badge/operational-in%20active%20use-2f6f9f) ![public release: 1.0.0-rc.1 community edition](https://img.shields.io/badge/public%20release-1.0.0--rc.1%20community%20edition-1f6feb) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Backend tests: 262 passing](https://img.shields.io/badge/backend%20tests-262%20passing-brightgreen)

![GDI — daily briefing over the 3D globe](docs/screenshots/final/desktop-briefing.png)

> Screenshots show headlines from publishers' public feeds as captured during development. This repository contains **no stored news content**: every installation fetches feeds itself and keeps them locally.

---

## Maturity

| Aspect | Assessment |
|---|---|
| **Operational maturity** | **Operational, in active use.** The API, ingestion worker and dedicated PostgreSQL run continuously on the author's Mac (uninterrupted since 2026-11-17 at assessment), collecting public feeds daily. |
| **Public edition** | **Community Edition.** Code only: no collected news content is included; every installation fetches feeds itself. |
| **Public release** | **1.0.0-rc.1, release candidate.** |
| **Supported platforms** | macOS 26 on Apple silicon (operational platform). Linux: the full backend suite runs in CI against PostgreSQL 17; the service installer uses launchd (macOS). Windows: not supported. |
| **Validation** | 2026-12-04: fresh clone on macOS: backend dependencies install, web tests and build. Linux CI on every pull request: database migrations and 262/262 backend tests on a fresh PostgreSQL 17. |
| **Before a stable 1.0.0** | A public, synthetic evaluation set for Ask GDI (the current answer-quality evaluation uses a private snapshot of collected content), and a clean-account install of the services. |

Operational maturity describes the author's own installation; public release maturity describes this repository.

## Executive overview

Defense and security developments are published every day by ministries, procurement agencies, companies and the press, in many languages. Following them means visiting many sites, sorting stories by country and capability area, and separating confirmed facts (an official contract award) from announcements, reporting and speculation.

**GDI** collects items from about 75 enabled sources — defense ministries and agencies, official procurement systems, company newsrooms and established defense press — and organises every story on a 3D globe by **country** and by five **domains**: Air, Land, Sea, Space, and Cyber & AI. A local language model writes a **daily briefing** and answers research questions (**Ask GDI**) from stored records, official award data and a knowledge graph. Every statement carries a numbered citation and is validated against its sources before it is shown. Market and procurement events carry an explicit **evidence level** (Confirmed, Announced, Reported, Anticipated, Signal).

## Why I built it

I wanted one honest picture of global defense developments: one that respects publishers (headline, short excerpt and a link back — never copied articles), separates official records from reporting, and lets AI summarise without letting it invent. Commercial intelligence platforms are expensive and closed; general-purpose chatbots answer fluently but without dependable sourcing. GDI explores how far a local model, a strict source policy and validation code can go.

## The solution

- **Source discipline first.** robots.txt enforced, per-host rate limits, no paywall or block workarounds, no full-text scraping; every source's policy is documented in [docs/SOURCES.md](docs/SOURCES.md).
- **Deterministic processing before AI**: gazetteer-based country detection, domain rules, entity extraction, a language gate and deduplication of syndicated copies.
- **AI on a short leash.** Summaries and answers are generated only from stored text; each statement must be supported by a cited record or it is removed; feed text is treated as untrusted input.
- **Evidence levels** for procurement events, so an anticipated tender is never presented as an award.

## Key capabilities (implemented)

- **Interactive 3D globe** coloured from stored records, with hover, selection, time ranges (Live, 7/30/90 days, custom) and a 2D fallback.
- **Country × domain views** with matching stories and links to the original publications.
- **Daily global briefing** with citations on every statement.
- **Ask GDI**: research questions answered from articles, official U.S. award records and the knowledge graph, with numbered citations, follow-ups, "show on globe" and an exportable report; it says so when evidence is insufficient.
- **Knowledge graph, timeline and contractor profiles** built from extracted entities and relationships, each with stored evidence.
- **Market intelligence**: international procurement events, official awards, indicative currency conversion from ECB reference rates, and lifecycle links by official identifiers.
- **Multilingual intake** with a language gate; machine translations are labelled as such and the original is kept.
- **Watch**: watchlists for countries, contractors, programmes and keywords, with alerts and an Atom feed.
- **Source health and provenance**: status, last fetch and errors per source; every article has a provenance record.

## See it in action

| Country and domain | Ask GDI with citations | Watchlists |
|---|---|---|
| ![Country](docs/screenshots/final/desktop-country-domain.png) | ![Ask](docs/screenshots/phase4/2-ask-answer-citations.png) | ![Watch](docs/screenshots/phase5/2-watch-editor.png) |

| Procurement layer | Sources and coverage | Mobile |
|---|---|---|
| ![Procurement](docs/screenshots/phase5/5-globe-procurement-layer.png) | ![Sources](docs/screenshots/phase5/7-sources-coverage.png) | ![Mobile](docs/screenshots/final/mobile-selected.png) |

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Public sources (fetched by each installation)"]
        RSS["Feeds, sitemaps, announcement pages<br/>ministries · companies · press"]
        OFF["Official records<br/>U.S. DoD contracts · national procurement APIs · ECB FX rates"]
    end
    subgraph Worker["Worker (Python)"]
        F["Fetch<br/>robots.txt · rate limits · retries"] --> N["Normalise, language gate, dedupe"] --> C["Classify<br/>country · domain · entities"]
        C --> AI1["AI summaries & briefing<br/>(validated, cited)"]
        C --> MK["Market events<br/>evidence levels"]
    end
    DB[("PostgreSQL 17<br/>articles · entities · graph · events<br/>full-text search")]
    API["FastAPI (127.0.0.1)<br/>globe · briefing · search · Ask · Watch"]
    WEB["React + Three.js globe<br/>(react-three-fiber)"]
    OL["Ollama (local)"]
    CL["Claude (optional, off by default,<br/>daily cap)"]

    RSS & OFF --> F
    C & AI1 & MK --> DB
    DB <--> API <--> WEB
    AI1 <--> OL
    API <-->|Ask GDI| OL
    API -.->|optional| CL
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/SOURCES.md](docs/SOURCES.md) · [docs/WATCH_AUTH.md](docs/WATCH_AUTH.md) · [docs/OPERATIONS.md](docs/OPERATIONS.md).

## AI implementation

| Concern | How it is handled |
|---|---|
| Where AI is used | Story summaries, briefing synthesis, labelled machine translation, Ask GDI answers, optional relevance assistance |
| Where deterministic code is used | Fetching and source policy, parsing, deduplication, country/domain classification, entity extraction, evidence levels, currency conversion, retrieval, and **validation of every AI statement against its citations** |
| Models | Local: Ollama (`qwen3.5:9b` by default). Optional cloud: Claude for Ask GDI only when an API key is configured, with a daily cap |
| Retrieval | PostgreSQL full-text search over articles and official records plus the knowledge graph; full-text, embedding and hybrid retrieval were compared ([docs/eval/](docs/eval/)) |
| Hallucination controls | Statement-level citation validation; unsupported statements dropped; explicit "insufficient evidence" answers; prompt-injection tests on feed text |
| Human oversight | A read-only analysis tool — it never acts in the world. Watchlist writes need a workspace token or a trusted private session |

Answer-accuracy evaluations, their caveats (some labels are model-assisted and not human-verified) and known gaps are recorded in [docs/PHASE4_REPORT.md](docs/PHASE4_REPORT.md) and [docs/PHASE5C2_REPORT.md](docs/PHASE5C2_REPORT.md). Those evaluations ran on a private snapshot of collected data that is not distributed.

## Practical value

**Intended benefits**: one place to follow defense developments by country and capability; faster orientation through a cited daily briefing; research answers whose every claim can be checked; and a clear line between official records and reporting.

**Demonstrated here**: 262 backend tests (ingestion, parsing, resilience, classification, AI validation, prompt injection, briefing citations and failure handling, market events, API, auth and rate limits) and 6 web tests pass in an isolated environment. No adoption or time-saving metrics are claimed.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, feedparser, httpx, `uv` |
| Database | PostgreSQL 17 (full-text search) |
| Web | React 19, TypeScript, Vite, Three.js via react-three-fiber/drei, d3-geo, topojson, Framer Motion |
| AI | Ollama (local); Anthropic API (optional) |
| Operations | macOS launchd services via `scripts/install.sh`; Playwright browser checks (`scripts/e2e.mjs`) |

## Security and responsible AI

See [SECURITY.md](SECURITY.md). GDI is a **reader**: it never posts, buys or contacts anyone. It binds to loopback; the read API has no sign-in and must not be exposed to the internet; writes need a token or a trusted private session. **Content responsibility:** publishers' content is fetched for personal, non-commercial research display with attribution and links; check each publisher's terms before any wider or commercial use. GDI handles only public, unclassified information.

## Installation and usage

**Verified:** macOS 26 (Apple silicon) with Python 3.12, PostgreSQL 17, Node.js 24 and Ollama. **Unverified:** Linux (the CI workflow runs the backend tests on Ubuntu with PostgreSQL 17). Windows is unsupported. Guide: [INSTALL.md](INSTALL.md) · settings: [CONFIGURATION.md](CONFIGURATION.md).

```bash
git clone https://github.com/jango-labs/global-defense-intelligence.git
cd global-defense-intelligence/backend && uv sync
GDI_TEST_DATABASE_URL=postgresql+psycopg://gdi@127.0.0.1:5432/gdi_test .venv/bin/python -m pytest -q tests
cd ../web && npm ci && npm test && npm run build
```

## Known limitations

- Coverage depends on what publishers expose publicly; several important sources have no usable feed and are link-only.
- Feeds expose recent items, so history begins when you install it.
- Classification is rule-based and can misclassify; uncertain items are counted separately.
- Relevance and translation labels used in evaluation are partly model-assisted and not human-verified.
- The Ask GDI evaluation suite (`backend/tests_ask`, 243 tests, 13 documented known gaps) needs a data snapshot and cannot run from this repository alone.
- One user on a private machine: the read API has no user accounts.
- The database timezone must be UTC.

## Roadmap

Under consideration, **not implemented**: activating more languages once their evaluation meets the precision bar, human verification of the review package, and configurable source lists in the UI. The phase plans in [docs/](docs/) record what was planned and delivered.

## Development philosophy

I defined GDI's purpose, its source and licensing policy, the evidence-level model and the rule that AI may only say what a citation supports; I made the architecture decisions and evaluated the results. The implementation was produced through **AI-assisted development** (Anthropic's Claude Code) under my direction and review, tested at each phase and refined from real use. I did not hand-write every line, and the AI did not set the requirements or judge the outcome on its own.

## Related projects

Part of [Jango Labs](https://github.com/jango-labs). Related: [GovCon Intelligence Agent](https://github.com/jango-labs/govcon-intelligence-agent) (U.S. federal contracting opportunities) and [GeoFusion AI](https://github.com/jango-labs/geofusion-ai) (geospatial data fusion).

## License

Code: [MIT](LICENSE). Third-party components and data notes: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). News content belongs to its publishers and is not part of this repository.
