// El revelado en la GPU: copia línea por línea de _pixels() y render() de backend/uku/core/develop.py.
// Si cambias una fórmula allá, cámbiala aquí. La prueba de paridad (window.ukuParity) compara los dos.

export const VERT = `#version 300 es
in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }`;

export const FRAG = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;

uniform sampler2D tex0;      // r, g, b lineal Rec.2020 y la guía fina
uniform sampler2D tex1;      // guía media, guía gruesa, color r y color b desenfocados
uniform sampler2D lut;       // 256 × 1: curva RGB, R, G, B
uniform vec2 uSize;          // tamaño de la foto (salida = foto)
uniform vec2 uOut;           // tamaño de lo que se dibuja (la foto o una versión chica para el histograma)
uniform vec4 uMap;           // dónde cae cada píxel en la salida (0-1): uMap.xy + (x, y desde arriba) * uMap.zw
uniform vec3 uBg;            // el fondo, fuera de la foto
uniform bool uClip;          // marcar en rojo lo quemado y en azul lo negro (J)
uniform bool uDetail;        // hay un pedazo a resolución completa
uniform vec4 uRoi;           // dónde está ese pedazo en la foto (0-1): izquierda, arriba, derecha, abajo
uniform sampler2D dtex0;     // el pedazo: como tex0 y tex1
uniform sampler2D dtex1;

uniform float uScale, uRot, uVert, uHoriz, uDist, uCaR, uCaB;
uniform bool uGeoIdent;
uniform int uTurn;           // cuartos de vuelta a la derecha
uniform vec2 uFlip;          // volteo horizontal, vertical (0 o 1)
uniform vec4 uCrop;          // recorte en el cuadro girado: izquierda, arriba, derecha, abajo
uniform vec2 uFrame;         // tamaño de la salida ya recortada (el mismo redondeo que el motor)
uniform vec3 uGain;
uniform float uEv;
uniform mat3 uCal;
uniform float uLensV, uLensM;
uniform float uNrC, uNrCd, uNrL, uNrLd, uSharp, uSharpMix, uSharpLim, uMask, uTexture, uClarity, uHaze;
uniform float uBp, uWp, uShadows, uHighlights, uContrast, uProfile;
uniform vec4 uZones;
uniform vec3 uSplits;
uniform bool uCurveRgb, uCurveCh;
uniform float uSat, uVib;
uniform float uHslH[8], uHslS[8], uHslL[8];
uniform bool uHslOn, uBw, uGradeOn;
uniform vec3 uGradeTint[4];
uniform float uGradeLum[4];
uniform float uGradeSplit, uGradeWidth;
uniform float uVig, uVigMid, uVigRound, uVigFeather;
uniform float uGrain, uGrainSize, uGrainRough;
uniform float uRefEdge;

out vec4 outColor;

const vec3 LUMA = vec3(0.2627, 0.6780, 0.0593);
const vec3 LUMA709 = vec3(0.2126, 0.7152, 0.0722);
// Rec.2020 → sRGB lineal, por columnas
const mat3 TO_SRGB = mat3(1.660491, -0.124550, -0.018151,
                          -0.587641, 1.132900, -0.100579,
                          -0.072850, -0.008349, 1.118730);
const float PI = 3.14159265358979;
const float CEN[9] = float[9](0.0, 30.0, 60.0, 120.0, 180.0, 225.0, 270.0, 315.0, 360.0);

float enc(float x) { return x <= 0.0031308 ? x * 12.92 : 1.055 * pow(max(x, 0.0031308), 1.0 / 2.4) - 0.055; }
vec3 enc3(vec3 c) { return vec3(enc(c.r), enc(c.g), enc(c.b)); }
float dec(float p) { return p <= 0.04045 ? p / 12.92 : pow((max(p, 0.04045) + 0.055) / 1.055, 2.4); }
float sstep(float e0, float e1, float x) { float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }

vec3 hsv2rgb(float h, float s, float v) {
  vec3 k = mod(h / 60.0 + vec3(0.0, 4.0, 2.0), 6.0);
  vec3 rgb = clamp(abs(k - 3.0) - 1.0, 0.0, 1.0);
  return v * mix(vec3(1.0), rgb, s);
}

vec3 rgb2hsv(vec3 c) {
  float mx = max(max(c.r, c.g), c.b);
  float mn = min(min(c.r, c.g), c.b);
  float d = mx - mn;
  float dd = max(d, 1e-6);
  float h = mx == c.r ? mod((c.g - c.b) / dd, 6.0) : (mx == c.g ? (c.b - c.r) / dd + 2.0 : (c.r - c.g) / dd + 4.0);
  h = d < 1e-6 ? 0.0 : h * 60.0;
  float s = mx > 1e-6 ? d / max(mx, 1e-6) : 0.0;
  return vec3(h, s, mx);
}

float hash01(float fx, float fy) {
  uint h = (uint(fx) * 0x27D4EB2Du) ^ (uint(fy) * 0x165667B1u);
  h ^= h >> 15u; h *= 0x2C1B3C6Du; h ^= h >> 12u; h *= 0x297A2D39u; h ^= h >> 15u;
  return float(h >> 8u) / 16777215.0;
}

float lutAt(float x, int ch) {
  float xc = clamp(x, 0.0, 1.0);
  float f = xc * 255.0;
  int i = int(min(floor(f), 254.0));
  float t = f - float(i);
  float a = texelFetch(lut, ivec2(i, 0), 0)[ch];
  float b = texelFetch(lut, ivec2(i + 1, 0), 0)[ch];
  return a * (1.0 - t) + b * t + (x - xc);
}

// del cuadro girado y volteado a la foto original (orient() en develop.py)
vec2 orient(vec2 q) {
  if (uFlip.x > 0.5) q.x = 1.0 - q.x;
  if (uFlip.y > 0.5) q.y = 1.0 - q.y;
  if (uTurn == 1) return vec2(q.y, 1.0 - q.x);
  if (uTurn == 2) return vec2(1.0 - q.x, 1.0 - q.y);
  if (uTurn == 3) return vec2(1.0 - q.y, q.x);
  return q;
}

// la foto en p (0-1): del pedazo a resolución completa si lo cubre, si no de la vista previa
vec4 T0(vec2 p) {
  if (uDetail) {
    vec2 q = (p - uRoi.xy) / (uRoi.zw - uRoi.xy);
    if (q.x >= 0.0 && q.x <= 1.0 && q.y >= 0.0 && q.y <= 1.0) return texture(dtex0, q);
  }
  return texture(tex0, p);
}
vec4 T1(vec2 p) {
  if (uDetail) {
    vec2 q = (p - uRoi.xy) / (uRoi.zw - uRoi.xy);
    if (q.x >= 0.0 && q.x <= 1.0 && q.y >= 0.0 && q.y <= 1.0) return texture(dtex1, q);
  }
  return texture(tex1, p);
}

float bump(float p, float a, float b) {
  float t = (p - a) / (b - a);
  float s = sin(PI * clamp(t, 0.0, 1.0));
  return (t > 0.0 && t < 1.0) ? s * s : 0.0;
}

void main() {
  vec2 uv = uMap.xy + vec2(gl_FragCoord.x, uOut.y - gl_FragCoord.y) * uMap.zw;   // como en Python: fila 0 arriba
  if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) { outColor = vec4(uBg, 1.0); return; }
  bool odd = uTurn == 1 || uTurn == 3;
  float W = odd ? uSize.y : uSize.x, H = odd ? uSize.x : uSize.y, M = max(W, H);   // el cuadro girado
  vec2 uf = vec2(mix(uCrop.x, uCrop.z, uv.x), mix(uCrop.y, uCrop.w, uv.y));         // sin recortar

  // geometría y ópticas: de dónde sale el píxel
  float x = (uf.x - 0.5) * (W / M) / uScale;
  float y = (uf.y - 0.5) * (H / M) / uScale;
  float c = cos(uRot), s = sin(uRot);
  float x1 = c * x + s * y, y1 = -s * x + c * y;
  x = x1 * (1.0 + 0.6 * uVert * y1);
  y = y1 * (1.0 + 0.6 * uHoriz * x1);
  float r2 = 4.0 * (x * x + y * y);
  float f = 1.0 + 0.12 * uDist * r2;
  x *= f; y *= f;
  float corner = (W * W + H * H) / (M * M);
  float lensT = sqrt(4.0 * (x * x + y * y) / corner);
  vec2 ug = vec2(x * M / W + 0.5, y * M / H + 0.5);
  vec2 ur = vec2(x * (1.0 + 0.0015 * uCaR) * M / W + 0.5, y * (1.0 + 0.0015 * uCaR) * M / H + 0.5);
  vec2 ub = vec2(x * (1.0 + 0.0015 * uCaB) * M / W + 0.5, y * (1.0 + 0.0015 * uCaB) * M / H + 0.5);
  bool outside = ug.x < 0.0 || ug.x > 1.0 || ug.y < 0.0 || ug.y > 1.0;
  ug = orient(ug); ur = orient(ur); ub = orient(ub);
  if (uGeoIdent) { ug = uv; ur = uv; ub = uv; outside = false; }
  W = uFrame.x; H = uFrame.y; M = max(W, H);                                         // la salida, para los efectos

  vec4 t0 = T0(ug);
  vec4 t1 = T1(ug);
  vec3 rgb = vec3(uGeoIdent ? t0.r : T0(ur).r, t0.g, uGeoIdent ? t0.b : T0(ub).b);
  float bs = t0.a, bm = t1.r, bl = t1.g, cr = t1.b, cb = t1.a;
  float lg0 = log2(dot(rgb, LUMA) + 1e-4);
  float r = rgb.r, g = rgb.g, b = rgb.b;

  if (uNrC > 0.0) {
    float tot = r + g + b;
    float sm = tot + 1e-4;
    float r0 = r / sm, b0 = b / sm;
    float diff = abs(r0 - cr) + abs(b0 - cb);
    float w = uNrC * (1.0 - sstep(0.0, 0.02 + 0.3 * (1.0 - uNrCd), diff));
    r = mix(r0, cr, w) * sm;
    b = mix(b0, cb, w) * sm;
    g = tot - r - b;
  }

  float lens = exp2(1.2 * uLensV * pow(min(lensT, 1.0), 1.0 + 4.0 * uLensM));
  rgb = vec3(r, g, b) * (uGain * lens);
  rgb = uCal * rgb;

  float delta = 0.0;
  float dS = lg0 - bs;
  if (uNrL > 0.0) {
    float e1 = 0.03 + 0.5 * (1.0 - uNrLd);
    float w = uNrL * (1.0 - sstep(0.0, e1, abs(dS)));
    delta += w * (mix(bs, bm, 0.35 * uNrL) - lg0);
  }
  if (uSharp > 0.0) {
    float d = clamp(lg0 - mix(bs, bm, uSharpMix), -uSharpLim, uSharpLim);
    float mk = uMask > 0.0 ? sstep(0.15 * uMask, 0.15 * uMask + 0.05, abs(bs - bm)) : 1.0;
    delta += 1.2 * uSharp * d * mk;
  }
  delta += 0.8 * uTexture * (bs - bm);
  delta += 0.5 * uClarity * clamp(bm - bl, -2.0, 2.0);
  rgb *= exp2(delta);

  if (uHaze != 0.0) {
    float air = exp2(bl) * uEv * lens;
    rgb = max((rgb - uHaze * air) / (1.0 - 0.5 * uHaze), 0.0);
  }

  // tono
  float L = dot(rgb, LUMA);
  float p = enc(max(L, 0.0));
  p = max((p - uBp) / (uWp - uBp), 0.0);
  float xs = min(p / 0.65, 1.0);
  p = p + 0.3 * uShadows * p * (1.0 - xs) * (1.0 - xs);
  p = p + 0.5 * uHighlights * sstep(0.35, 1.0, p) * (p - 0.35);
  if (uHighlights < 0.0) {        // bajar altas luces también recoge lo que pasa de blanco, sobre el brillo de la zona
    float pb = enc(max(L * exp2(clamp(bm - lg0, -4.0, 4.0)), 0.0));
    pb = max((pb - uBp) / (uWp - uBp), 0.0);
    pb = pb + 0.5 * uHighlights * sstep(0.35, 1.0, pb) * (pb - 0.35);
    float q = max(pb - 0.8, 0.0);
    p = p + q / (1.0 - 4.0 * uHighlights * q) - q;
  }
  float pc = clamp(p, 0.0, 1.0);
  p = p + 0.9 * uContrast * (pc * pc * (3.0 - 2.0 * pc) - pc);
  if (uProfile > 0.5) {
    pc = clamp(p, 0.0, 1.0);
    p = p + 0.15 * (pc * pc * (3.0 - 2.0 * pc) - pc);
  }
  p = p + 0.12 * (uZones.x * bump(p, 0.0, uSplits.y) + uZones.y * bump(p, uSplits.x, uSplits.z)
                  + uZones.z * bump(p, uSplits.y, 1.0) + uZones.w * bump(p, uSplits.z, 2.0 - uSplits.z));
  if (uCurveRgb) p = lutAt(p, 0);
  if (uProfile > 0.5 && p > 0.9) p = 0.9 + 0.1313 * tanh((p - 0.9) * 10.0);
  float Ln = dec(max(p, 0.0));
  rgb = L > 1e-6 ? rgb * (Ln / max(L, 1e-6)) : vec3(Ln);

  // intensidad y saturación
  float mx = max(max(rgb.r, rgb.g), rgb.b);
  float mn = min(min(rgb.r, rgb.g), rgb.b);
  float chroma = (mx - mn) / (mx + 1e-6);
  float fs = max((1.0 + uSat) * (1.0 + uVib * (1.0 - chroma)), 0.0);
  rgb = Ln + (rgb - Ln) * fs;

  // a sRGB
  rgb = max(TO_SRGB * rgb, 0.0);
  float Y = dot(rgb, LUMA709);
  mx = max(max(rgb.r, rgb.g), rgb.b);
  float k = Y < 1.0 ? (1.0 - Y) / max(mx - Y, 1e-6) : 0.0;
  if (mx > 1.0) rgb = Y + (rgb - Y) * k;
  vec3 e = enc3(clamp(rgb, 0.0, 1.0));

  if (uHslOn) {
    vec3 hsv = rgb2hsv(e);
    int i = 0;
    for (int j = 0; j < 8; j++) if (CEN[j] <= hsv.x) i = j;
    float t = (hsv.x - CEN[i]) / (CEN[i + 1] - CEN[i]);
    int jn = (i + 1) % 8;
    float dh = mix(uHslH[i], uHslH[jn], t) * 30.0;
    float ds = mix(uHslS[i], uHslS[jn], t);
    float dl = mix(uHslL[i], uHslL[jn], t);
    e = hsv2rgb(mod(hsv.x + dh, 360.0), clamp(hsv.y * (1.0 + ds), 0.0, 1.0), hsv.z);
    e = clamp(e * (1.0 + 0.5 * dl * hsv.y), 0.0, 1.0);
  }

  if (uBw) e = vec3(dot(e, LUMA709));

  if (uGradeOn) {
    float yy = dot(e, LUMA709);
    float wh = sstep(uGradeSplit - uGradeWidth, uGradeSplit + uGradeWidth, yy);
    float ws = 1.0 - wh;
    float wm = 4.0 * ws * wh;
    ws *= 1.0 - 0.5 * wm;
    wh *= 1.0 - 0.5 * wm;
    float wz[4] = float[4](ws, wm, wh, 1.0);
    for (int z = 0; z < 4; z++) e += wz[z] * (uGradeTint[z] + uGradeLum[z]);
    e = clamp(e, 0.0, 1.0);
  }

  if (uCurveCh) {
    e = clamp(vec3(lutAt(e.r, 1), lutAt(e.g, 2), lutAt(e.b, 3)), 0.0, 1.0);
  }

  if (uVig != 0.0) {
    float qx = (uv.x - 0.5) * 2.0, qy = (uv.y - 0.5) * 2.0;
    float rr = (uVigRound + 1.0) / 2.0;
    if (W >= H) qx *= mix(1.0, W / H, rr); else qy *= mix(1.0, H / W, rr);
    float d = sqrt(qx * qx + qy * qy) / sqrt(2.0);
    float start = 0.2 + 0.7 * uVigMid;
    float m = sstep(start, start + 0.02 + 0.6 * uVigFeather, d);
    e = uVig < 0.0 ? e * (1.0 + 0.9 * uVig * m) : mix(e, vec3(1.0), 0.9 * uVig * m);
  }
  if (uGrain > 0.0) {
    float cell = (M / uRefEdge) * (1.5 + 4.0 * uGrainSize);
    float gx = uv.x * W / cell, gy = uv.y * H / cell;
    float ix = floor(gx), iy = floor(gy);
    float fx = gx - ix, fy = gy - iy;
    fx = fx * fx * (3.0 - 2.0 * fx);
    fy = fy * fy * (3.0 - 2.0 * fy);
    float n00 = hash01(ix, iy), n10 = hash01(ix + 1.0, iy);
    float n01 = hash01(ix, iy + 1.0), n11 = hash01(ix + 1.0, iy + 1.0);
    float n = mix(mix(n00, n10, fx), mix(n01, n11, fx), fy);
    n = mix(n, n00, 0.5 * uGrainRough);
    e += (n - 0.5) * 0.2 * uGrain;
  }
  if (uClip) {
    if (max(max(e.r, e.g), e.b) >= 0.999) e = vec3(1.0, 0.0, 0.0);
    else if (max(max(e.r, e.g), e.b) <= 0.002) e = vec3(0.0, 0.35, 1.0);
  }
  if (outside) e = vec3(0.0);
  outColor = vec4(clamp(e, 0.0, 1.0), 1.0);
}`;


// Pasa la foto ya revelada (con sus mipmaps) a la pantalla, achicada con buen filtro, donde va según el zoom.
export const PRESENT = `#version 300 es
precision highp float;
uniform sampler2D img;
uniform vec4 uMap;
uniform vec2 uOut;
uniform vec3 uBg;
out vec4 outColor;
void main() {
  vec2 uv = uMap.xy + vec2(gl_FragCoord.x, uOut.y - gl_FragCoord.y) * uMap.zw;
  if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) { outColor = vec4(uBg, 1.0); return; }
  outColor = vec4(texture(img, vec2(uv.x, 1.0 - uv.y), -0.35).rgb, 1.0);
}`;
