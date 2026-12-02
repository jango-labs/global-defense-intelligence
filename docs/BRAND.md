# GDI brand identity: "Tactical Intelligence Network"

Implemented from the selected Option 3 direction. The reference image's eagle is not used: the brief asked for a neutral international identity with no
national or U.S.-specific insignia, so the emblem is a shield carrying a metallic Earth, radar, orbital tracking and restrained red intelligence nodes.
No flags, no stars, no eagle, no national colours.

## Design
* Palette: graphite `#0a0e13`, gunmetal `#222a33`, steel `#3a4651`, tactical olive `#6f7f47` / `#9bad6e`, metallic silver, and red `#e5322d` used only for intelligence nodes and links.
* Earth: 1,363 real land points (Natural Earth 1:110m, public domain) sampled on an even Fibonacci lattice, drawn on an orthographic sphere. Continents are geographic, not artwork.
* Network nodes sit at real places spread over every inhabited continent; the links are illustrative, not claims about any relationship.
* Lettering is vector outlines of Rajdhani Bold (the font the app already uses; SIL OFL), generated into paths, so the SVGs have no font dependency.

## Animation (about 6.4 s, then idle)
| Time | Event |
|---|---|
| 0 - 1.4 s | dark field, radar rings, tick scale, expanding pulse, sweep |
| 0.9 - 2.9 s | globe fades in; one controlled metallic light sweep crosses it |
| 2 - 3.8 s | globe rotates (decelerating), orbital rings draw on, satellites appear |
| 3.5 - 5.2 s | red nodes pop in one by one, links draw between them |
| 4.6 - 5.9 s | GLOBAL DEFENSE INTELLIGENCE wordmark reveals |
| 4.9 - 6.6 s | shield and GDI plate illuminate, settle into idle (slow rotation, sweep, pulsing nodes) |

No flashing, no particles, no camera movement.

## Where it is used
* **Opening reveal** (`Splash`): once per browser session, on top of the app. The app and globe load underneath, so it never delays usability. Skip button, Esc / Enter / click dismiss it. *Menu > Replay the opening sequence* shows it again; `/?intro` forces it, `/?nosplash` suppresses it.
* **Header mark** (`BrandMark`): the compact emblem, inline SVG, animated with CSS transforms only (radar sweep, orbiting satellite, node pulse). It does not replay the intro.
* **Stage** `/?brand=hero` (live) and `/?brand=hero&freeze=1` (final frame) are for design review and poster capture.

## Architecture and cost
* One 2D canvas, no second WebGL pipeline (the globe's Three.js renderer is untouched). Pure function of time (`heroCanvas.ts`), shared by the live loop and the frozen frame.
* Canvas backing store is capped at about 2800 x 1600 px (4K displays are scaled up by the browser); device pixel ratio is capped at 2. Idle drops to 24 fps.
* Pauses when the tab is hidden or the stage is off screen (IntersectionObserver + `visibilitychange`); header animations are paused while the tab is hidden.
* `prefers-reduced-motion`: the intro is replaced by a static emblem for under 2 s; the header mark does not animate.
* No canvas 2D support: same static emblem fallback.
* The hero code and land dataset are a separate lazily loaded chunk (55 KB, 17 KB gzip), fetched only when the intro is shown. The header mark is a pre-rendered string.
* Responsive compositions: landscape 16:9 and portrait 900 x 1260 layouts (wordmark on two lines), selected from the window aspect ratio; each asset below has its own composition.

## Assets (`web/public/brand/`, regenerate with `npm run brand:data && npm run brand`)
| File | Use |
|---|---|
| `gdi-emblem.svg` / `.png` (1200 x 1440, transparent) | emblem alone |
| `gdi-logo.svg` / `.png` (2400 x 1824, transparent) | stacked logo with wordmark |
| `gdi-logo-horizontal.svg` / `.png` (2400 x 576, transparent) | horizontal lockup |
| `gdi-icon.svg`, `icon-512.png`, `icon-192.png` | application icon (simplified square emblem) |
| `icon-maskable-512.png`, `apple-touch-icon.png` (180) | maskable / iOS icon with safe zone |
| `favicon.svg`, `favicon-32.png`, `favicon-16.png`, `favicon-48.png`, `favicon.ico` | favicon (icon detail built for 16 px: heavier strokes, no lettering) |
| `og-image.svg` / `.png` (1200 x 630) | social preview, composed for that format |
| `docs/screenshots/brand/hero-poster-4k.jpg` | 4K frame of the finished hero |

`web/index.html` declares the icons, manifest and Open Graph / Twitter tags. The `og:image` URL is relative; set an absolute URL if the portal is ever published where scrapers need it.

## Validation (2026-11-16)
* Vitest 6/6; browser suite 183/183 (brand block: splash once per session, replay, reduced-motion static fallback, header mark, responsive stage).
* Desktop, tablet and phone sequences captured in `docs/screenshots/brand/seq-*`; before/after in `before-after-comparison.png`.
* Mac Mini M4, 5 runs each: load 141 / 143 / 161 ms (before / after / with intro); JS heap 23.8 / 22.9 / 27.1 MB; globe frame time unchanged (median 16.7 ms, p95 about 16.8 ms). GPU and per-process memory not measured.

