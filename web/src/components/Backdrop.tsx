// Atmospheric background: gradient sky, horizon haze and faint original silhouettes of a fighter, warship,
// armoured vehicle, satellite and radar around the edges. Purely decorative: aria-hidden, no pointer events,
// kept to low opacity so it never competes with the globe or the panels.
export function Backdrop() {
  return (
    <div className="gdi-backdrop" aria-hidden>
      <svg className="sil sil-jet" viewBox="0 0 320 140">
        <defs>
          <linearGradient id="silg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3b5b9a" /><stop offset="1" stopColor="#0d1a33" /></linearGradient>
        </defs>
        {/* three-quarter view fighter, nose toward the right */}
        <path fill="url(#silg)" d="M318 64c-10-3-26-6-44-7l-30-2-18-12-34-34h-12l16 40-46 3-22-26h-9l6 28-20 3-20 4 20 4 20 3-6 28h9l22-26 46 3-16 40h12l34-34 18-12 30-2c18-1 34-4 44-7z" />
        <path fill="#6f8fd6" opacity=".35" d="M250 58c10 0 22 2 30 4l-30 3z" />
      </svg>
      <svg className="sil sil-sat" viewBox="0 0 260 160">
        <g fill="url(#silg)">
          <rect x="108" y="58" width="44" height="44" rx="4" />
          <rect x="6" y="66" width="92" height="28" rx="2" />
          <rect x="162" y="66" width="92" height="28" rx="2" />
          <rect x="98" y="77" width="10" height="6" />
          <rect x="152" y="77" width="10" height="6" />
          <path d="M130 58V40m-14-8a14 14 0 0 1 28 0z" />
        </g>
        <g stroke="#7894d8" strokeWidth="1" opacity=".35">
          {[24, 42, 60, 78, 180, 198, 216, 234].map((x) => <path key={x} d={`M${x} 66v28`} />)}
          <path d="M6 80h92M162 80h92" />
        </g>
      </svg>
      <svg className="sil sil-tank" viewBox="0 0 360 140">
        <g fill="url(#silg)">
          <path d="M70 58h96l14 18H58z" />
          <rect x="174" y="61" width="150" height="7" rx="3" />
          <path d="M24 78h260l18 18H8z" />
          <path d="M30 98h246c12 0 22 9 22 20s-10 20-22 20H30C18 138 8 129 8 118s10-20 22-20z" />
        </g>
        <g fill="#0a1428">{[40, 76, 112, 148, 184, 220, 256].map((x) => <circle key={x} cx={x} cy={118} r={12} />)}</g>
      </svg>
      <svg className="sil sil-radar" viewBox="0 0 140 180">
        <g fill="url(#silg)">
          <path d="M64 90h12l10 86H54z" />
          <path d="M18 34c22-18 82-18 104 0l-8 10c-20-12-68-12-88 0z" />
          <path d="M70 40l-4 50h8z" />
          <rect x="30" y="160" width="80" height="16" rx="2" />
        </g>
      </svg>
      <svg className="sil sil-ship" viewBox="0 0 520 160">
        <g fill="url(#silg)">
          <path d="M8 112h504l-30 32H44z" />
          <path d="M150 112V84h40V64h22V40h8V22h4v18h8v24h22v20h56v28z" />
          <path d="M60 112v-10h30v-4h40v4h-40v10zM360 112V96h70v16z" />
          <path d="M226 22l-2-14h4zM120 98h18v14h-18z" />
        </g>
      </svg>
      <div className="haze" />
      <div className="vignette" />
    </div>
  );
}
