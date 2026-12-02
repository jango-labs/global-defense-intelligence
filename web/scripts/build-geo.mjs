// Build-time geography preparation (run: npm run geo).
// Inputs: Natural Earth 1:50m / 1:110m admin-0 countries via the `world-atlas` package (public domain).
// Outputs:
//   public/geo/countries-50m.json, countries-110m.json  TopoJSON, copied verbatim for border rendering
//   public/geo/idmap-4096.png, idmap-2048.png            equirectangular country-index rasters (lossless, no anti-aliasing)
//   public/geo/countries.json                            country index: idx, ISO 3166 codes, name, region, centroid
//   ../data/countries.json                               same index, consumed by the backend seed
// The ID map encodes (index + 1) as R + 256*G; 0 = ocean. It is rasterised with an exact even-odd scanline fill so
// every pixel decodes to exactly one country (canvas fills would anti-alias borders into invalid colours).
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { deflateSync } from 'node:zlib';
import { createRequire } from 'node:module';
import { feature } from 'topojson-client';
import { geoCentroid, geoArea } from 'd3-geo';

const require = createRequire(import.meta.url);
const countries = require('i18n-iso-countries');
const here = new URL('.', import.meta.url).pathname;
const pub = here + '../public/geo/';
mkdirSync(pub, { recursive: true });

const topo50 = JSON.parse(readFileSync(require.resolve('world-atlas/countries-50m.json'), 'utf8'));
const topo110 = JSON.parse(readFileSync(require.resolve('world-atlas/countries-110m.json'), 'utf8'));
writeFileSync(pub + 'countries-50m.json', JSON.stringify(topo50));
writeFileSync(pub + 'countries-110m.json', JSON.stringify(topo110));

// Features without an ISO numeric id in Natural Earth: map by name to codes in common use (user-assigned codes marked).
const NAME_CODES = {
  Kosovo: ['XK', 'XKX'],               // user-assigned, widely used
  'N. Cyprus': ['XN', 'XNC'],          // not ISO; disputed territory
  Somaliland: ['XS', 'XSL'],           // not ISO; disputed territory
  'Indian Ocean Ter.': ['XI', 'XIO'],
  'Ashmore and Cartier Is.': ['XA', 'XAC'],
  'Siachen Glacier': ['XG', 'XSG'],
};

const R = {
  NORTH_AMERICA: 'US CA GL BM PM'.split(' '),
  LATIN_AMERICA: 'MX GT BZ SV HN NI CR PA CU JM HT DO PR BS TT BB AG DM GD KN LC VC AW CW SX BQ VG VI KY TC AI MS BL MF CO VE GY SR EC PE BO BR PY UY AR CL FK GS'.split(' '),
  EUROPE_NATO: 'GB IE FR BE NL LU DE AT CH LI IT SM VA MT ES PT AD MC IS NO SE FI DK EE LV LT PL CZ SK HU SI HR BA RS ME XK MK AL GR BG RO MD UA BY RU TR CY XN GG JE IM FO AX GI'.split(' '),
  MIDDLE_EAST: 'EG IL PS LB SY JO IQ IR SA KW BH QA AE OM YE'.split(' '),
  AFRICA: 'MA DZ TN LY EH MR ML NE TD SD SS ER DJ ET SO XS KE UG RW BI TZ CD CG GA GQ CM CF NG BJ TG GH CI LR SL GN GW SN GM CV BF AO ZM ZW MW MZ MG MU SC KM NA BW ZA LS SZ ST SH RE YT IO'.split(' '),
};
function regionOf(a2) {
  for (const [k, list] of Object.entries(R)) if (list.includes(a2)) return k;
  if (a2 === 'AQ') return 'ANTARCTICA';
  return 'ASIA_PACIFIC'; // remaining: Asia (incl. Central/South Asia, Caucasus) and Oceania
}

const fc = feature(topo50, topo50.objects.countries);
const rows = [];
fc.features.forEach((f, i) => {
  const name = f.properties.name;
  let a2 = f.id ? countries.numericToAlpha2(f.id) : undefined;
  let a3 = f.id ? countries.numericToAlpha3(f.id) : undefined;
  if (!a2 && NAME_CODES[name]) [a2, a3] = NAME_CODES[name];
  if (!a2) throw new Error(`no code for feature ${i} ${name} id=${f.id}`);
  const officialName = countries.getName(a2, 'en', { select: 'alias' }) || name;
  // label/focus point: centroid of the largest polygon, so overseas territories (e.g. French Guiana) do not drag it away
  const polys = f.geometry.type === 'MultiPolygon' ? f.geometry.coordinates.map((c) => ({ type: 'Polygon', coordinates: c })) : [f.geometry];
  const main = polys.reduce((a, b) => (geoArea(b) > geoArea(a) ? b : a));
  const c = geoCentroid(main);
  rows.push({ idx: i, iso_numeric: f.id ?? null, iso2: a2, iso3: a3, name, display_name: officialName, region: regionOf(a2), centroid: [+c[0].toFixed(3), +c[1].toFixed(3)], area: geoArea(f) });
});
// Some features share an ISO code (e.g. split dependencies): keep them but flag duplicates for the backend.
const seen = new Map();
for (const r of rows) seen.set(r.iso2, (seen.get(r.iso2) ?? 0) + 1);
for (const r of rows) r.shared_code = seen.get(r.iso2) > 1;
writeFileSync(pub + 'countries.json', JSON.stringify(rows.map(({ area, ...r }) => r)));
writeFileSync(here + '../../data/countries.json', JSON.stringify(rows.map(({ area, ...r }) => r), null, 1));

// ---- exact scanline rasteriser ----
function rasterise(W, H) {
  const ids = new Uint16Array(W * H);
  const order = rows.map((r) => r.idx).sort((a, b) => rows[b].area - rows[a].area); // big first; enclaves overwrite
  for (const idx of order) {
    const g = fc.features[idx].geometry;
    const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates;
    for (const rings of polys) {
      let minLat = 90, maxLat = -90;
      const edges = [];
      for (const raw of rings) {
        // unwrap longitudes so rings that cross the antimeridian stay continuous (e.g. Wrangel Island, Fiji);
        // the fill below is repeated at -360/0/+360 so the wrapped part lands on the other edge of the raster
        const ring = [raw[0].slice()];
        for (let k = 1; k < raw.length; k++) {
          let lon = raw[k][0];
          const prev = ring[k - 1][0];
          while (lon - prev > 180) lon -= 360;
          while (lon - prev < -180) lon += 360;
          ring.push([lon, raw[k][1]]);
        }
        for (let k = 0; k < ring.length - 1; k++) {
        const [x0, y0] = ring[k], [x1, y1] = ring[k + 1];
        if (y0 === y1) continue;
        edges.push(x0, y0, x1, y1);
        minLat = Math.min(minLat, y0, y1); maxLat = Math.max(maxLat, y0, y1);
        }
      }
      const yStart = Math.max(0, Math.floor((90 - maxLat) / 180 * H - 0.5));
      const yEnd = Math.min(H - 1, Math.ceil((90 - minLat) / 180 * H - 0.5));
      const xs = [];
      for (let y = yStart; y <= yEnd; y++) {
        const lat = 90 - (y + 0.5) * 180 / H;
        xs.length = 0;
        for (let e = 0; e < edges.length; e += 4) {
          const y0 = edges[e + 1], y1 = edges[e + 3];
          if ((y0 <= lat && y1 > lat) || (y1 <= lat && y0 > lat)) {
            const t = (lat - y0) / (y1 - y0);
            const lon = edges[e] + t * (edges[e + 2] - edges[e]);
            xs.push((lon + 180) / 360 * W - 0.5);
          }
        }
        xs.sort((a, b) => a - b);
        for (let k = 0; k + 1 < xs.length; k += 2) for (const shift of [-W, 0, W]) {
          const a = Math.max(0, Math.ceil(xs[k] + shift)), b = Math.min(W - 1, Math.floor(xs[k + 1] + shift));
          for (let x = a; x <= b; x++) ids[y * W + x] = idx + 1;
        }
      }
    }
  }
  return ids;
}

const crcTable = new Uint32Array(256).map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc32 = (buf) => { let c = 0xffffffff; for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function chunk(type, data) {
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type), data]);
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td));
  return Buffer.concat([len, td, crc]);
}
function png(W, H, ids) {
  const raw = Buffer.alloc((W * 3 + 1) * H);
  for (let y = 0; y < H; y++) {
    raw[y * (W * 3 + 1)] = 0;
    for (let x = 0; x < W; x++) {
      const v = ids[y * W + x], o = y * (W * 3 + 1) + 1 + x * 3;
      raw[o] = v & 255; raw[o + 1] = v >> 8; raw[o + 2] = 0;
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw, { level: 9 })), chunk('IEND', Buffer.alloc(0))]);
}
for (const W of [4096, 2048]) {
  const t = Date.now();
  const ids = rasterise(W, W / 2);
  writeFileSync(pub + `idmap-${W}.png`, png(W, W / 2, ids));
  console.log(`idmap-${W}.png in ${Date.now() - t} ms`);
}
// sanity check: no raster row may be (almost) entirely land outside Antarctica's latitudes
{
  const W = 2048, H = 1024, ids = rasterise(W, H);
  for (let y = 0; y < H * 0.8; y++) {
    let land = 0; for (let x = 0; x < W; x++) if (ids[y * W + x]) land++;
    if (land > W * 0.9) throw new Error(`row ${y} (lat ${(90 - (y + 0.5) * 180 / H).toFixed(1)}) is ${land}/${W} land: antimeridian fill bug`);
  }
}
console.log(`${rows.length} features; regions:`, Object.entries(rows.reduce((m, r) => ((m[r.region] = (m[r.region] ?? 0) + 1), m), {})));
