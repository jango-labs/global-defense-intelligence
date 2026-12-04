# Changelog

All notable changes to the public edition are recorded here. Versioning follows [Semantic Versioning](https://semver.org/).

## [1.0.0-rc.1] — Release candidate (community edition)

- Maturity reassessed: GDI is in active operational use; the public community edition is a release candidate.
- CI: `GDI_STATE_DIR` set in a step (runner context); grouped dependency updates.
- Declared package versions aligned with the release version.
- Repository rulesets protect `main` and release tags.
- Clean-install validation from a fresh clone on macOS plus full backend suite on Linux CI (see README → Maturity).

## [0.9.0] — Beta (first public edition)

Initial public release of the code developed through phases 1–5C-2 (see the phase reports in `docs/`).

### Included
- 3D globe, country × domain views, daily cited briefing, Ask GDI with statement-level citation validation.
- Knowledge graph, timeline, contractor profiles; Watch watchlists and alerts.
- Market intelligence with evidence levels, official procurement sources and ECB reference-rate conversion.
- Multilingual intake with a language gate, labelled machine translation and provenance records.

### Changed for publication
- State directory configurable with `GDI_STATE_DIR`; test database with `GDI_TEST_DATABASE_URL`.
- A currency test that depended on the current date now uses a fixed date.
- Web dependency security update (`cross-spawn`).
- Removed private operating notes, logs, collected-content review packages and machine-specific details.

### Known gaps
- See "Known limitations" in the README.
