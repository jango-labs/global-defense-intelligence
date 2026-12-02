# Contributing to Global Defense Intelligence (GDI)

Thank you for your interest. Global Defense Intelligence (GDI) is an independent Jango Labs project maintained by one person, so response times vary.

1. Open an issue before a large change, so we can agree on the approach first.
2. Run the checks before opening a pull request: `cd backend && uv sync && .venv/bin/python -m pytest -q tests` (needs a PostgreSQL 17 test database, see INSTALL.md) and `cd web && npm ci && npm test && npm run build`. All must pass.
3. Only official RSS/Atom feeds and official public records. Never add page scraping, paywall or robots.txt workarounds, or a source whose terms forbid automated access.
4. Do not commit stored articles, database dumps or evaluation snapshots built from real feed content.
5. Every AI statement shown to a user must stay validated against cited sources; keep the prompt-injection tests passing.
6. Never commit secrets, `.env` files, personal data or database files. If you expose a key by accident, revoke it first; deleting the file is not enough.

By contributing you agree that your contribution is licensed under the repository's license (see [LICENSE](LICENSE)).
