import mark from './mark.generated.mjs';

/** Compact animated GDI emblem for the application header: pre-rendered inline SVG, CSS-only motion (radar sweep, orbiting satellite, node pulse) on the compositor. */
export function BrandMark({ size = 46 }: { size?: number }) {
  return <span className="brand-mark" style={{ width: size * (200 / 240), height: size }} dangerouslySetInnerHTML={{ __html: mark }} />;
}
