import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame, useThree, type ThreeEvent } from '@react-three/fiber';
import { OrbitControls, Line, Html, PerformanceMonitor } from '@react-three/drei';
import * as THREE from 'three';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { countryAt, featureRings, lineSegmentsOnSphere, lonLatToVec3, vec3ToLonLat, type GeoBundle } from './geo';
import { atmosphereFragment, atmosphereVertex, surfaceFragment, surfaceVertex } from './shaders';

export interface FocusRequest { lon: number; lat: number; nonce: number }

export interface GlobeProps {
  geo: GeoBundle;
  state: Uint8Array; // 256 * 4
  stateVersion: number;
  hoverIdx: number;
  selIdx: number;
  volumeMode: boolean;
  reducedMotion: boolean;
  hiQuality: boolean;
  focus: FocusRequest | null;
  resetNonce: number;
  centerOffsetPx: number; // shift the globe horizontally to sit between side panels
  centerOffsetYPx: number; // shift the globe vertically (positive = up), e.g. above a bottom sheet
  fitRadiusPx: number; // on-screen globe radius the camera eases toward (computed from the free layout area)
  onHover: (idx: number, clientX: number, clientY: number) => void;
  onSelect: (idx: number | null) => void;
  labelFor: (idx: number) => string;
}

const FOV = 32;
const MIN_DIST = 1.42;
const MAX_DIST = 12; // far enough that the fitted size is reachable on tall/narrow viewports
const IDLE_RESUME_MS = 4500;
const HOME = { lon: 12, lat: 22 };

/** Sub-solar point from the current UTC time (simple approximation; ignores the equation of time). */
export function sunLonLat(date = new Date()): [number, number] {
  const start = Date.UTC(date.getUTCFullYear(), 0, 0);
  const doy = (date.getTime() - start) / 86400000;
  const decl = -23.44 * Math.cos(((2 * Math.PI) / 365) * (doy + 10));
  const hours = date.getUTCHours() + date.getUTCMinutes() / 60;
  let lon = -(hours - 12) * 15;
  if (lon < -180) lon += 360;
  return [lon, decl];
}

function fitDistance(viewH: number, rpx: number) {
  const k = ((rpx * 2) / viewH) * Math.tan(((FOV / 2) * Math.PI) / 180);
  return 1 / Math.sin(Math.atan(k));
}

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function Scene(p: GlobeProps & { onMeshDouble: () => void }) {
  const { camera, size, gl } = useThree();
  const controls = useRef<OrbitControlsImpl>(null);
  const interacting = useRef(false);
  const lastInteract = useRef(-Infinity); // rotate immediately on load
  const userZoomed = useRef(false);
  const anim = useRef<{ from: THREE.Vector3; to: THREE.Vector3; d0: number; d1: number; t0: number; dur: number; resume?: boolean } | null>(null);
  const offset = useRef(p.centerOffsetPx);
  const offsetY = useRef(p.centerOffsetYPx);
  const labelRef = useRef<HTMLDivElement>(null);
  // test hooks (used by the Playwright suite): camera state and screen position of a country's centroid
  useEffect(() => {
    const w = window as unknown as Record<string, unknown>;
    w.__gdi = { camera, controls, size, surface, atmosphere, autoRotate: () => controls.current?.autoRotate ?? false };
    w.__gdiGlobe = () => { // on-screen centre and radius of the globe (tests: overlap with panels)
      const d = camera.position.length(), dir = camera.position.clone().normalize();
      const up = new THREE.Vector3(0, 1, 0).sub(dir.clone().multiplyScalar(dir.y)).normalize();
      const limb = dir.clone().multiplyScalar(1 / d).add(up.multiplyScalar(Math.sqrt(1 - 1 / (d * d))));
      const toPx = (v: THREE.Vector3) => { const q = v.clone().project(camera); return [((q.x + 1) / 2) * size.width, ((1 - q.y) / 2) * size.height]; };
      const [cx, cy] = toPx(new THREE.Vector3()), [lx, ly] = toPx(limb);
      return { cx, cy, r: Math.hypot(lx - cx, ly - cy) };
    };
    w.__gdiProject = (name: string) => {
      const c = p.geo.countries.find((x) => x.name === name); if (!c) return null;
      const v = lonLatToVec3(c.centroid[0], c.centroid[1], 1).project(camera);
      return { x: ((v.x + 1) / 2) * size.width, y: ((1 - v.y) / 2) * size.height, facing: lonLatToVec3(c.centroid[0], c.centroid[1]).dot(camera.position.clone().normalize()) };
    };
  });

  // ---------- textures & materials ----------
  const idTex = useMemo(() => {
    const t = new THREE.TextureLoader().load(p.geo.idmapUrl);
    t.magFilter = THREE.NearestFilter; t.minFilter = THREE.NearestFilter; t.generateMipmaps = false;
    t.colorSpace = THREE.NoColorSpace; t.wrapS = THREE.RepeatWrapping;
    return t;
  }, [p.geo.idmapUrl]);
  const stateTex = useMemo(() => {
    const t = new THREE.DataTexture(p.state, 256, 1, THREE.RGBAFormat);
    t.magFilter = THREE.NearestFilter; t.minFilter = THREE.NearestFilter; t.needsUpdate = true;
    return t;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { stateTex.image.data = p.state; stateTex.needsUpdate = true; }, [p.state, p.stateVersion, stateTex]);

  const sunDir = useMemo(() => { const [lon, lat] = sunLonLat(); return lonLatToVec3(lon, lat); }, []);
  const surface = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: surfaceVertex, fragmentShader: surfaceFragment,
    uniforms: {
      idMap: { value: idTex }, stateTex: { value: stateTex }, sunDir: { value: sunDir }, time: { value: 0 },
      volumeMode: { value: 0 }, nightStrength: { value: 0.38 }, hoverIdx: { value: -1 }, selIdx: { value: -1 },
    },
  }), [idTex, stateTex, sunDir]);
  const shell = (R: number, power: number, intensity: number, a: string, b: string) => new THREE.ShaderMaterial({
    vertexShader: atmosphereVertex, fragmentShader: atmosphereFragment,
    uniforms: { sunDir: { value: sunDir }, limbK: { value: 1 / Math.sqrt(1 - 1 / (R * R)) }, power: { value: power }, intensity: { value: intensity },
                colorA: { value: new THREE.Color(a) }, colorB: { value: new THREE.Color(b) } },
    side: THREE.BackSide, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
  });
  // two layers: a tight luminous limb and a wide, faint haze for depth (restrained, no bloom pass)
  const atmosphere = useMemo(() => shell(1.12, 3.0, 0.78, '#5f8dff', '#7a55f0'), [sunDir]); // eslint-disable-line react-hooks/exhaustive-deps
  const haze = useMemo(() => shell(1.38, 2.2, 0.22, '#3f6bff', '#6a3fe0'), [sunDir]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    surface.uniforms.hoverIdx.value = p.hoverIdx;
    surface.uniforms.selIdx.value = p.selIdx;
    surface.uniforms.volumeMode.value = p.volumeMode ? 1 : 0;
  }, [p.hoverIdx, p.selIdx, p.volumeMode, surface]);

  // ---------- borders, stars ----------
  const borderGeom = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(lineSegmentsOnSphere(p.geo.borders.coordinates, 1.0012), 3));
    return g;
  }, [p.geo]);
  const stars = useMemo(() => {
    const n = p.hiQuality ? 1400 : 600, a = new Float32Array(n * 3);
    let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < n; i++) { const v = new THREE.Vector3(rnd() * 2 - 1, rnd() * 2 - 1, rnd() * 2 - 1).normalize().multiplyScalar(40 + rnd() * 20); a.set([v.x, v.y, v.z], i * 3); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(a, 3)); return g;
  }, [p.hiQuality]);

  // ---------- outlines for hovered / selected countries ----------
  const segFor = (idx: number, r: number) => {
    if (idx < 0) return null;
    const pts: THREE.Vector3[] = [];
    for (const ring of featureRings(p.geo.features[idx], r)) for (let i = 0; i < ring.length - 1; i++) pts.push(ring[i], ring[i + 1]);
    return pts.length ? pts : null;
  };
  const hoverSeg = useMemo(() => (p.hoverIdx !== p.selIdx ? segFor(p.hoverIdx, 1.0028) : null), [p.hoverIdx, p.selIdx, p.geo]); // eslint-disable-line react-hooks/exhaustive-deps
  const selSeg = useMemo(() => segFor(p.selIdx, 1.0035), [p.selIdx, p.geo]); // eslint-disable-line react-hooks/exhaustive-deps
  const selAnchor = useMemo(() => {
    if (p.selIdx < 0) return null;
    const [lon, lat] = p.geo.countries[p.selIdx].centroid;
    return lonLatToVec3(lon, lat, 1.01);
  }, [p.selIdx, p.geo]);

  // ---------- camera fitting ----------
  const homeDistance = () => Math.min(MAX_DIST, Math.max(MIN_DIST + 0.25, fitDistance(size.height, p.fitRadiusPx)));
  useEffect(() => { lonLatToVec3(HOME.lon, HOME.lat, homeDistance(), camera.position); camera.lookAt(0, 0, 0); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const startAnim = (lon: number, lat: number, dist: number, resume = false) => {
    const from = camera.position.clone().normalize();
    const to = lonLatToVec3(lon, lat);
    anim.current = { from, to, d0: camera.position.length(), d1: dist, t0: performance.now(), dur: p.reducedMotion ? 1 : Math.min(1600, 700 + from.angleTo(to) * 420), resume };
  };
  useEffect(() => {
    if (!p.focus) return;
    // centre the country; if the user has not zoomed, also settle at the size that fits the area left free by the panels
    startAnim(p.focus.lon, p.focus.lat, userZoomed.current ? camera.position.length() : homeDistance());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.focus?.nonce]);
  useEffect(() => {
    if (!p.resetNonce) return;
    userZoomed.current = false;
    startAnim(HOME.lon, HOME.lat, homeDistance(), true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.resetNonce]);

  // ---------- keyboard navigation (when the canvas has focus) ----------
  useEffect(() => {
    const el = (gl.domElement.closest('.gdi-canvas-wrap') as HTMLElement | null) ?? gl.domElement;
    const onKey = (e: KeyboardEvent) => {
      const c = controls.current; if (!c) return;
      const step = 0.12;
      const sph = new THREE.Spherical().setFromVector3(camera.position);
      if (e.key === 'ArrowLeft') sph.theta -= step; else if (e.key === 'ArrowRight') sph.theta += step;
      else if (e.key === 'ArrowUp') sph.phi = Math.max(0.15, sph.phi - step); else if (e.key === 'ArrowDown') sph.phi = Math.min(Math.PI - 0.15, sph.phi + step);
      else if (e.key === '+' || e.key === '=') sph.radius = Math.max(MIN_DIST, sph.radius * 0.88);
      else if (e.key === '-' || e.key === '_') sph.radius = Math.min(MAX_DIST, sph.radius * 1.12);
      else return;
      e.preventDefault();
      anim.current = null; userZoomed.current ||= e.key.length === 1; lastInteract.current = performance.now();
      camera.position.setFromSpherical(sph); c.update();
    };
    el.addEventListener('keydown', onKey);
    return () => el.removeEventListener('keydown', onKey);
  }, [camera, gl]);

  // ---------- frame loop ----------
  const tmp = useMemo(() => new THREE.Vector3(), []);
  useFrame((state, dt) => {
    surface.uniforms.time.value = p.reducedMotion ? 0 : state.clock.elapsedTime;
    const c = controls.current;
    const now = performance.now();
    if (anim.current) {
      const a = anim.current;
      const t = Math.min(1, (now - a.t0) / a.dur), k = ease(t);
      const dir = new THREE.Vector3().copy(a.from);
      const ang = a.from.angleTo(a.to);
      if (ang > 1e-4) {
        const axis = new THREE.Vector3().crossVectors(a.from, a.to).normalize();
        if (axis.lengthSq() < 1e-8) axis.set(0, 1, 0);
        dir.applyAxisAngle(axis, ang * k);
      }
      camera.position.copy(dir.multiplyScalar(a.d0 + (a.d1 - a.d0) * k));
      camera.lookAt(0, 0, 0);
      if (t >= 1) { lastInteract.current = a.resume ? -Infinity : now; anim.current = null; } // Home: rotation resumes at once
    }
    if (c) {
      const idle = !interacting.current && now - lastInteract.current > IDLE_RESUME_MS;
      c.autoRotate = !p.reducedMotion && idle && p.hoverIdx < 0 && p.selIdx < 0 && !anim.current;
      c.rotateSpeed = 0.35 * Math.max(0.25, (camera.position.length() - 1) / 2.4);
      if (!anim.current) c.update();
    }
    // continuous fit: when panels open/close or the window resizes, ease the globe to the size of the free area
    if (!userZoomed.current && !anim.current && !interacting.current) {
      const L = camera.position.length(), target = homeDistance();
      if (Math.abs(L - target) > 0.002) camera.position.setLength(p.reducedMotion ? target : L + (target - L) * Math.min(1, dt * 4));
    }
    // horizontal re-centering between side panels
    const tx = p.centerOffsetPx, ty = p.centerOffsetYPx;
    const cam = camera as THREE.PerspectiveCamera;
    if (Math.abs(offset.current - tx) > 0.5 || Math.abs(offsetY.current - ty) > 0.5 || cam.view === null || cam.view.fullWidth !== size.width || cam.view.fullHeight !== size.height) {
      const k = p.reducedMotion ? 1 : Math.min(1, dt * 6);
      offset.current += (tx - offset.current) * k;
      offsetY.current += (ty - offsetY.current) * k;
      cam.setViewOffset(size.width, size.height, -offset.current, offsetY.current, size.width, size.height);
    }
    // callout: hide when the selected country turns away from the viewer
    if (labelRef.current && selAnchor) {
      const facing = tmp.copy(selAnchor).normalize().dot(camera.position.clone().normalize());
      labelRef.current.style.opacity = String(Math.max(0, Math.min(1, (facing - 0.15) * 4)));
    }
  });

  // ---------- pointer handling ----------
  const pick = (e: ThreeEvent<PointerEvent | MouseEvent>) => { const [lon, lat] = vec3ToLonLat(e.point); return countryAt(p.geo, lon, lat); };
  const onMove = (e: ThreeEvent<PointerEvent>) => {
    if (interacting.current && e.buttons) return; // dragging: do not flicker hover
    e.stopPropagation();
    p.onHover(pick(e), e.nativeEvent.clientX, e.nativeEvent.clientY);
  };
  const onClick = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 6) return; // that was a drag
    e.stopPropagation();
    lastInteract.current = performance.now();
    const idx = pick(e);
    p.onSelect(idx >= 0 ? idx : null);
  };
  const onDouble = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    p.onMeshDouble();
    if (pick(e) < 0) { p.onSelect(null); userZoomed.current = false; startAnim(HOME.lon, HOME.lat, homeDistance()); }
  };

  return (
    <>
      <PerformanceMonitor onDecline={() => gl.setPixelRatio(Math.max(1, gl.getPixelRatio() - 0.5))} />
      <OrbitControls
        ref={controls} makeDefault enablePan={false} enableDamping dampingFactor={0.08}
        minDistance={MIN_DIST} maxDistance={MAX_DIST} zoomSpeed={0.6} autoRotateSpeed={0.32}
        onStart={() => { interacting.current = true; anim.current = null; }}
        onEnd={() => { interacting.current = false; lastInteract.current = performance.now(); }}
        onChange={(e) => { if (interacting.current && e) userZoomed.current = true; }}
      />
      <points geometry={stars}><pointsMaterial size={0.08} color="#9bb4ff" transparent opacity={0.55} sizeAttenuation depthWrite={false} /></points>
      <mesh material={surface} onPointerMove={onMove} onPointerOut={() => p.onHover(-1, 0, 0)} onClick={onClick} onDoubleClick={onDouble}>
        <sphereGeometry args={[1, p.hiQuality ? 192 : 112, p.hiQuality ? 128 : 72]} />
      </mesh>
      <lineSegments geometry={borderGeom} renderOrder={1}>
        <lineBasicMaterial color="#5d8bff" transparent opacity={0.62} depthWrite={false} blending={THREE.AdditiveBlending} />
      </lineSegments>
      {hoverSeg && <Line points={hoverSeg} segments color="#3ee8ff" lineWidth={1.8} transparent opacity={0.95} depthWrite={false} renderOrder={2} />}
      {selSeg && <Line points={selSeg} segments color="#f5c451" lineWidth={2.4} transparent opacity={1} depthWrite={false} renderOrder={3} />}
      <mesh material={haze} scale={1.38} renderOrder={0}><sphereGeometry args={[1, 64, 48]} /></mesh>
      <mesh material={atmosphere} scale={1.12} renderOrder={0}><sphereGeometry args={[1, 96, 64]} /></mesh>
      {selAnchor && p.selIdx >= 0 && (
        <Html position={selAnchor} zIndexRange={[20, 10]} style={{ pointerEvents: 'none' }}>
          <div ref={labelRef} className="gdi-callout"><span className="gdi-callout-dot" /><span className="gdi-callout-line" /><span className="gdi-callout-label">{p.labelFor(p.selIdx)}</span></div>
        </Html>
      )}
    </>
  );
}

export function Globe(props: GlobeProps) {
  const [hidden, setHidden] = useState(document.hidden);
  const down = useRef<{ x: number; y: number } | null>(null);
  const meshDbl = useRef(0);
  const [localReset, setLocalReset] = useState(0);
  useEffect(() => {
    const on = () => setHidden(document.hidden);
    document.addEventListener('visibilitychange', on);
    return () => document.removeEventListener('visibilitychange', on);
  }, []);
  return (
    <div
      className="gdi-canvas-wrap"
      tabIndex={0}
      role="application"
      aria-label="Interactive globe. Drag to rotate, scroll or plus and minus keys to zoom, arrow keys to rotate, Escape to clear the selection."
      onPointerDown={(e) => { down.current = { x: e.clientX, y: e.clientY }; }}
      onDoubleClick={() => setTimeout(() => { if (performance.now() - meshDbl.current > 400) { props.onSelect(null); setLocalReset((n) => n + 1); } }, 0)}
    >
    <Canvas
      className="gdi-canvas"
      frameloop={hidden ? 'never' : 'always'}
      dpr={props.hiQuality ? [1, 2] : [1, 1.5]}
      camera={{ fov: FOV, near: 0.05, far: 200, position: [3.4, 0.6, 0] }}
      gl={{ antialias: true, powerPreference: 'high-performance', alpha: true }}
      onPointerMissed={(e) => {
        const d = down.current;
        if (e.type === 'click' && (!d || Math.hypot(e.clientX - d.x, e.clientY - d.y) < 6)) props.onSelect(null);
      }}
    >
      <Scene {...props} resetNonce={props.resetNonce + localReset} onMeshDouble={() => { meshDbl.current = performance.now(); }} />
    </Canvas>
    </div>
  );
}
