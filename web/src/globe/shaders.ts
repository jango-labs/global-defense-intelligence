// GLSL for the globe surface and atmosphere. Country identity comes from an equirectangular ID raster
// (R + 256*G = country index + 1); per-country news state comes from a 256x1 data texture
// (R = freshness 0/1/2, G = volume 0..255, B = hover/selected flags).

export const surfaceVertex = /* glsl */ `
varying vec3 vObj;
varying vec3 vWorldNormal;
varying vec3 vWorldPos;
void main() {
  vObj = position;
  vWorldNormal = normalize(mat3(modelMatrix) * normal);
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}`;

export const surfaceFragment = /* glsl */ `
precision highp float;
uniform sampler2D idMap;
uniform sampler2D stateTex;
uniform vec3 sunDir;
uniform float time;
uniform float volumeMode;
uniform float nightStrength;
uniform float hoverIdx;
uniform float selIdx;
varying vec3 vObj;
varying vec3 vWorldNormal;
varying vec3 vWorldPos;
const float PI = 3.14159265359;

float gridLine(float v, float step, float w) {
  float f = abs(fract(v / step + 0.5) - 0.5) * step;
  return 1.0 - smoothstep(0.0, w, f);
}

void main() {
  vec3 n = normalize(vObj);
  float lat = asin(clamp(n.y, -1.0, 1.0));
  float lon = atan(-n.z, n.x);
  vec2 uv = vec2(lon / (2.0 * PI) + 0.5, lat / PI + 0.5);
  vec3 idc = texture2D(idMap, uv).rgb;
  float id = floor(idc.r * 255.0 + 0.5) + floor(idc.g * 255.0 + 0.5) * 256.0; // index + 1, 0 = ocean
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(cameraPosition - vWorldPos);
  float ndl = dot(N, normalize(sunDir));
  float day = smoothstep(-0.45, 0.40, ndl);
  float light = mix(1.0 - nightStrength, 1.0, day);
  float fres = pow(1.0 - max(dot(N, V), 0.0), 2.6);

  vec3 col;
  if (id < 0.5) {
    // ocean: deep blue, darker toward the centre of the disc, faint graticule, restrained sun glint
    col = mix(vec3(0.020, 0.055, 0.135), vec3(0.060, 0.150, 0.360), pow(fres, 0.8));
    float latD = lat * 180.0 / PI, lonD = lon * 180.0 / PI;
    float polar = 1.0 - smoothstep(55.0, 72.0, abs(latD)); // fade where meridians converge
    float g = max(gridLine(latD, 15.0, 0.12) * (abs(latD) > 80.0 ? 0.0 : 1.0), gridLine(lonD, 15.0, 0.12) * polar);
    col += vec3(0.10, 0.20, 0.45) * g * 0.22;
    vec3 H = normalize(normalize(sunDir) + V);
    col += vec3(0.25, 0.45, 1.0) * pow(max(dot(N, H), 0.0), 24.0) * 0.06 * day;
  } else {
    vec4 st = texture2D(stateTex, vec2((id - 0.5) / 256.0, 0.5));
    float fresh = floor(st.r * 255.0 + 0.5);
    float vol = st.g;
    vec3 land = vec3(0.105, 0.150, 0.300);
    vec3 week = vec3(0.150, 0.340, 0.860);
    vec3 dayc = vec3(0.520, 0.300, 1.000);
    if (volumeMode > 0.5) {
      col = vol > 0.0 ? mix(vec3(0.07, 0.16, 0.45), vec3(0.62, 0.40, 1.0), pow(vol, 0.6)) : land;
    } else {
      float pulse = 0.88 + 0.12 * sin(time * 1.6);
      col = fresh > 1.5 ? dayc * pulse : (fresh > 0.5 ? week : land);
    }
    float hov = abs(id - 1.0 - hoverIdx) < 0.5 ? 1.0 : 0.0;
    float sel = abs(id - 1.0 - selIdx) < 0.5 ? 1.0 : 0.0;
    col = mix(col, col + vec3(0.10, 0.45, 0.55), hov * 0.55);
    col = mix(col, col * 1.25 + vec3(0.10, 0.07, 0.16), sel * 0.7);
    col *= 0.85 + 0.25 * fres;
  }
  col *= light;
  // night side keeps a cool, low glow so countries stay readable
  col += (1.0 - day) * vec3(0.010, 0.020, 0.060);
  // electric rim
  col += vec3(0.22, 0.42, 1.0) * fres * 0.45 + vec3(0.50, 0.30, 1.0) * pow(fres, 4.0) * 0.45;
  // colours above are authored directly in display (sRGB) space, so no colour-space conversion is applied
  gl_FragColor = vec4(col, 1.0);
}`;

export const atmosphereVertex = /* glsl */ `
varying vec3 vN;
varying vec3 vV;
void main() {
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vN = normalize(mat3(modelMatrix) * normal);
  vV = normalize(cameraPosition - wp.xyz);
  gl_Position = projectionMatrix * viewMatrix * wp;
}`;

export const atmosphereFragment = /* glsl */ `
uniform vec3 sunDir;
uniform float limbK;      // 1 / sqrt(1 - 1/R^2): maps the shell's back-face angle so the planet's limb is 1.0
uniform float power;
uniform float intensity;
uniform vec3 colorA;
uniform vec3 colorB;
varying vec3 vN;
varying vec3 vV;
void main() {
  float d = dot(normalize(vN), normalize(vV));
  // back faces of a shell at radius R: brightest against the planet's limb, fading to zero at the shell's edge
  float a = pow(clamp(-d * limbK, 0.0, 1.0), power);
  float lit = max(dot(-normalize(vN), normalize(sunDir)), 0.0);
  vec3 c = mix(colorA, colorB, 0.5 - 0.5 * lit);   // day side cooler cyan-blue, night side deeper violet
  gl_FragColor = vec4(c * (0.7 + 0.3 * lit), a * intensity);
}`;
