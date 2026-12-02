# Third-party notices

Direct dependencies of this repository and their licences, generated from the installed packages. Transitive dependencies carry their own licence files in `node_modules/` and the Python virtual environment.


## Backend (`backend/`)

| Package | Version | Licence | Source |
|---|---|---|---|
| alembic | 1.20.1 | MIT | PyPI |
| fastapi | 0.162.5 | MIT | PyPI |
| feedparser | 6.0.14 | BSD-2-Clause | PyPI |
| httpx | 0.28.1 | BSD-3-Clause | PyPI |
| psycopg | 3.3.9 | LGPL-3.0-only | PyPI |
| pydantic-settings | 2.16.2 | MIT | PyPI |
| PyYAML | 6.0.3 | MIT | PyPI |
| SQLAlchemy | 2.1.8 | MIT | PyPI |
| uvicorn | 0.54.0 | BSD-3-Clause | PyPI |
| pytest | 9.2.0 | MIT | PyPI |
| respx | 0.23.1 | BSD-3-Clause | PyPI |

## Web (`web/`)

| Package | Version | Licence | Source |
|---|---|---|---|
| @fontsource-variable/inter | 5.3.0 | OFL-1.1 | npm |
| @fontsource/rajdhani | 5.3.0 | OFL-1.1 | npm |
| @react-three/drei | 10.7.9 | MIT | npm |
| @react-three/fiber | 9.8.2 | MIT | npm |
| d3-geo | 3.1.2 | ISC | npm |
| framer-motion | 14.13.0 | MIT | npm |
| lucide-react | 1.72.0 | ISC | npm |
| react | 19.3.1 | MIT | npm |
| react-dom | 19.3.1 | MIT | npm |
| three | 0.187.0 | MIT | npm |
| topojson-client | 3.1.0 | ISC | npm |
| @tailwindcss/vite | 4.3.5 | MIT | npm (dev) |
| @types/d3-geo | 3.1.1 | MIT | npm (dev) |
| @types/react | 19.3.0 | MIT | npm (dev) |
| @types/react-dom | 19.3.0 | MIT | npm (dev) |
| @types/three | 0.187.0 | MIT | npm (dev) |
| @types/topojson-client | 3.1.5 | MIT | npm (dev) |
| @vitejs/plugin-react | 6.3.0 | MIT | npm (dev) |
| axe-core | 4.14.0 | MPL-2.0 | npm (dev) |
| i18n-iso-countries | 7.14.0 | MIT | npm (dev) |
| opentype.js | 1.3.4 | MIT | npm (dev) |
| playwright-core | 1.64.1 | Apache-2.0 | npm (dev) |
| tailwindcss | 4.3.5 | MIT | npm (dev) |
| typescript | 7.0.2 | Apache-2.0 | npm (dev) |
| vite | 8.3.8 | MIT | npm (dev) |
| vitest | 5.1.0 | MIT | npm (dev) |
| world-atlas | 2.0.2 | ISC | npm (dev) |


## Data and content

- **No news content is distributed.** The application fetches publishers' public RSS/Atom feeds at run time and stores headlines, links and the publisher's own short excerpt locally. See [docs/SOURCES.md](docs/SOURCES.md) for every source, its access policy and licensing notes.
- Country boundaries in `web/public/geo/`: Natural Earth (public domain) via `world-atlas`.
- Screenshots in `docs/screenshots/` show headlines from public feeds as captured during development, for illustration only; the headlines remain the property of their publishers.
- The GDI emblem and brand assets in `web/public/brand/` were created for this project.

