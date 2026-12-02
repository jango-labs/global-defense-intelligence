// Geography helpers shared by the globe, the picking code and the 2D fallback.
// Coordinate convention (must match the shaders): x = cos(lat)cos(lon), y = sin(lat), z = -cos(lat)sin(lon).
import * as THREE from 'three';
import { feature, mesh } from 'topojson-client';
import type { Topology, GeometryCollection } from 'topojson-specification';
import type { Feature, Geometry, MultiLineString } from 'geojson';

export interface CountryMeta { idx: number; iso_numeric: string | null; iso2: string; iso3: string; name: string; display_name: string; region: string; centroid: [number, number]; shared_code: boolean }

export interface GeoBundle {
  countries: CountryMeta[];
  features: Feature<Geometry, { name: string }>[];
  borders: MultiLineString;
  idmap: { width: number; height: number; data: Uint8ClampedArray };
  idmapUrl: string;
  byIso2: Map<string, number[]>;
}

const DEG = Math.PI / 180;
export function lonLatToVec3(lon: number, lat: number, r = 1, out = new THREE.Vector3()): THREE.Vector3 {
  const cl = Math.cos(lat * DEG);
  return out.set(r * cl * Math.cos(lon * DEG), r * Math.sin(lat * DEG), -r * cl * Math.sin(lon * DEG));
}
export function vec3ToLonLat(v: THREE.Vector3): [number, number] {
  const n = v.clone().normalize();
  return [Math.atan2(-n.z, n.x) / DEG, Math.asin(Math.max(-1, Math.min(1, n.y))) / DEG];
}

/** Country index (0-based) at a geographic position, or -1 for ocean. O(1) lookup in the ID raster. */
export function countryAt(geo: GeoBundle, lon: number, lat: number): number {
  const { width: W, height: H, data } = geo.idmap;
  const x = Math.min(W - 1, Math.max(0, Math.floor(((lon + 180) / 360) * W)));
  const y = Math.min(H - 1, Math.max(0, Math.floor(((90 - lat) / 180) * H)));
  const o = (y * W + x) * 4;
  const v = data[o] + data[o + 1] * 256;
  return v - 1;
}

async function loadImageData(url: string) {
  // onload rather than img.decode(): decode() can stay pending while the tab is in the background
  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const i = new Image();
    i.onload = () => resolve(i);
    i.onerror = () => reject(new Error(`could not load ${url}`));
    i.src = url;
  });
  const c = document.createElement('canvas');
  c.width = img.naturalWidth; c.height = img.naturalHeight;
  const ctx = c.getContext('2d', { willReadFrequently: true })!;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(img, 0, 0);
  const d = ctx.getImageData(0, 0, c.width, c.height);
  return { width: c.width, height: c.height, data: d.data };
}

export async function loadGeo(hi: boolean): Promise<GeoBundle> {
  const idmapUrl = hi ? '/geo/idmap-4096.png' : '/geo/idmap-2048.png';
  const [countries, topo50, topoBorder, idmap] = await Promise.all([
    fetch('/geo/countries.json').then((r) => r.json() as Promise<CountryMeta[]>),
    fetch('/geo/countries-50m.json').then((r) => r.json() as Promise<Topology>),
    hi ? Promise.resolve(null) : fetch('/geo/countries-110m.json').then((r) => r.json() as Promise<Topology>),
    loadImageData(idmapUrl),
  ]);
  const obj = topo50.objects.countries as GeometryCollection<{ name: string }>;
  const fc = feature(topo50, obj);
  const bt = topoBorder ?? topo50;
  const borders = mesh(bt, bt.objects.countries as GeometryCollection);
  const byIso2 = new Map<string, number[]>();
  for (const c of countries) byIso2.set(c.iso2, [...(byIso2.get(c.iso2) ?? []), c.idx]);
  return { countries, features: fc.features as Feature<Geometry, { name: string }>[], borders, idmap, idmapUrl, byIso2 };
}

/** Flattened line-segment positions for a set of lon/lat line strings, densified so long edges follow the sphere. */
export function lineSegmentsOnSphere(lines: number[][][], r: number, maxStepDeg = 1.5): Float32Array {
  const out: number[] = [];
  const a = new THREE.Vector3(), b = new THREE.Vector3(), p = new THREE.Vector3(), q = new THREE.Vector3();
  for (const line of lines) {
    for (let i = 0; i < line.length - 1; i++) {
      const [lon0, lat0] = line[i], [lon1, lat1] = line[i + 1];
      if (Math.abs(lon1 - lon0) > 180) continue; // antimeridian jump
      lonLatToVec3(lon0, lat0, r, a); lonLatToVec3(lon1, lat1, r, b);
      const steps = Math.max(1, Math.ceil(Math.max(Math.abs(lon1 - lon0), Math.abs(lat1 - lat0)) / maxStepDeg));
      for (let s = 0; s < steps; s++) {
        p.copy(a).lerp(b, s / steps).setLength(r);
        q.copy(a).lerp(b, (s + 1) / steps).setLength(r);
        out.push(p.x, p.y, p.z, q.x, q.y, q.z);
      }
    }
  }
  return new Float32Array(out);
}

/** Outline rings of one country feature as polylines of Vector3 (for highlight outlines). */
export function featureRings(f: Feature<Geometry>, r: number, minPoints = 4): THREE.Vector3[][] {
  const g = f.geometry;
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : [];
  const rings: THREE.Vector3[][] = [];
  for (const poly of polys) for (const ring of poly) {
    if (ring.length < minPoints) continue;
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i < ring.length; i++) {
      const [lon, lat] = ring[i];
      if (i > 0) {
        const [plon, plat] = ring[i - 1];
        if (Math.abs(lon - plon) > 180) { if (pts.length > 1) rings.push(pts.splice(0)); else pts.length = 0; }
        const steps = Math.ceil(Math.max(Math.abs(lon - plon) % 180, Math.abs(lat - plat)) / 1.5);
        for (let s = 1; s < steps; s++) pts.push(lonLatToVec3(plon + ((lon - plon) * s) / steps, plat + ((lat - plat) * s) / steps, r));
      }
      pts.push(lonLatToVec3(lon, lat, r));
    }
    if (pts.length > 1) rings.push(pts);
  }
  return rings;
}
