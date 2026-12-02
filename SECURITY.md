# Security Policy

## Reporting a vulnerability

Please report privately through GitHub's **Report a vulnerability** (Security Advisories) on this repository rather than opening a public issue. Include steps to reproduce. This is an independent, volunteer-maintained project: we aim to acknowledge reports within 7 days, and there is no bounty.

## Design safeguards (as implemented)

- **Loopback by default**; the read API has no sign-in and must not be exposed publicly. Watchlist writes require a workspace token or a trusted private-network session.
- **Source policy**: official feeds only, honest user agent, robots.txt enforced (RFC 9309), per-host rate limits; 401/403/429 are recorded, never bypassed. Full article bodies are never fetched or stored.
- **AI boundary**: summaries and answers are generated only from stored feed text and official records; every statement is checked against its citations before display; feed text is treated as untrusted (prompt-injection tests).
- **Secrets** come from the environment (a 0600 env file outside the repo); admin endpoints are disabled when no admin token is set.
- **Security headers, input validation and rate limits** on the API (covered by tests).

## Limits of these safeguards

Automated tests, secret scanning and dependency audits reduce risk; they do not prove the software is free of vulnerabilities. This project has not had an independent security assessment. It is designed for a single owner on a trusted personal machine; do not expose it directly to the internet.

## Your responsibilities

Keep secrets out of the repository, rotate any credential you accidentally expose, keep dependencies updated, and respect the terms of every data source and AI provider you enable.
