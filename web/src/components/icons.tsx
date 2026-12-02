// Original line/solid artwork for the five defense domains and the logo (drawn for GDI; no third-party assets).
import type { DomainKey } from '../lib/api';

type P = { className?: string; size?: number };

export const AirIcon = ({ className, size = 28 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="currentColor" aria-hidden>
    <path d="M24 3c1.4 0 2.2 2 2.2 4.6v9.6l16.3 9.2v4l-16.3-4.6v9.4l5 3.9v3.2L24 40.2l-7.2 2.1v-3.2l5-3.9v-9.4L5.5 30.4v-4l16.3-9.2V7.6C21.8 5 22.6 3 24 3Z" />
  </svg>
);
export const LandIcon = ({ className, size = 28 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="currentColor" aria-hidden>
    <path d="M14 17h17l3 5h-23z" />
    <rect x="29" y="17.6" width="16" height="2.4" rx="1" />
    <path d="M6 23h34l3 6H4z" />
    <path d="M7 30h33c2.6 0 4.6 2.1 4.6 4.6S42.6 39 40 39H8c-2.6 0-4.6-2-4.6-4.4S4.4 30 7 30Zm2 2.6a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm7 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm7 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm7 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm7 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4Z" fillRule="evenodd" />
  </svg>
);
export const SeaIcon = ({ className, size = 28 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="currentColor" aria-hidden>
    <path d="M23 8h2v6h-2z" />
    <path d="M19 14h10l1 5H18z" />
    <path d="M14 19h20v5H14z" />
    <path d="M4 25h40l-4.5 8.5H8.5z" />
    <path d="M30 22h9v1.6h-9z" />
    <path d="M3 38c3 0 3-1.6 6-1.6s3 1.6 6 1.6 3-1.6 6-1.6 3 1.6 6 1.6 3-1.6 6-1.6 3 1.6 6 1.6 3-1.6 6-1.6v2.2c-3 0-3 1.6-6 1.6s-3-1.6-6-1.6-3 1.6-6 1.6-3-1.6-6-1.6-3 1.6-6 1.6-3-1.6-6-1.6-3 1.6-6 1.6z" opacity=".7" />
  </svg>
);
export const SpaceIcon = ({ className, size = 28 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="currentColor" aria-hidden>
    <g transform="rotate(-45 24 24)">
      <rect x="19" y="18" width="10" height="12" rx="1.5" />
      <rect x="2" y="20" width="14" height="8" rx="0.8" />
      <rect x="32" y="20" width="14" height="8" rx="0.8" />
      <rect x="16" y="23.2" width="3" height="1.6" />
      <rect x="29" y="23.2" width="3" height="1.6" />
      <path d="M24 30v4m-4 4a4 4 0 0 1 8 0z" stroke="currentColor" strokeWidth="1.6" fill="none" />
      <path d="M6.6 20v8M11.3 20v8M36.6 20v8M41.3 20v8" stroke="#0a1224" strokeWidth="0.9" />
    </g>
  </svg>
);
export const CyberIcon = ({ className, size = 28 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden>
    <rect x="13" y="13" width="22" height="22" rx="3.5" />
    <path d="M19 8v5M24 8v5M29 8v5M19 35v5M24 35v5M29 35v5M8 19h5M8 24h5M8 29h5M35 19h5M35 24h5M35 29h5" />
    <path d="M19.5 29l3-10h3l3 10M20.6 25.5h6.8" strokeWidth="2" />
    <path d="M31 19.5v9" strokeWidth="2" />
  </svg>
);

export const DOMAIN_ICON: Record<DomainKey, (p: P) => React.ReactElement> = { air: AirIcon, land: LandIcon, sea: SeaIcon, space: SpaceIcon, cyber_ai: CyberIcon };

export const Logo = ({ size = 52 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden>
    <defs>
      <linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#7cc4ff" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient>
      <radialGradient id="lgf" cx=".5" cy=".4" r=".7"><stop offset="0" stopColor="#13306b" /><stop offset="1" stopColor="#050b18" /></radialGradient>
    </defs>
    <path d="M32 3 56 12v18c0 15-10 26-24 31C18 56 8 45 8 30V12Z" fill="url(#lgf)" stroke="url(#lg)" strokeWidth="2.6" />
    <circle cx="32" cy="31" r="14" fill="none" stroke="url(#lg)" strokeWidth="2.2" />
    <path d="M18 31h28M20 24h24M20 38h24M32 17c-6.5 8-6.5 20 0 28M32 17c6.5 8 6.5 20 0 28" fill="none" stroke="url(#lg)" strokeWidth="1.7" />
  </svg>
);
