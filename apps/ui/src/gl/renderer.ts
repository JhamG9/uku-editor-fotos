// El lienzo WebGL2 del revelado en vivo. Va aparte de React: recibe la foto (texturas float16) y los ajustes,
// y dibuja. El lienzo es del tamaño del visor en píxeles de pantalla, así que se ve nítido a cualquier zoom:
//  · alejado (cada píxel de pantalla cubre uno o más de la vista previa): se revela la foto entera en una textura
//    con mipmaps y se pasa a la pantalla achicada con buen filtro. Mover o hacer zoom no vuelve a revelar.
//  · de cerca: se revela directo cada píxel de pantalla, y con los píxeles reales del RAW si ya llegó el pedazo
//    a resolución completa (setDetail).
// También calcula el histograma (y la miniatura del navegador) con una versión chica del mismo render.
import { FRAG, PRESENT, VERT } from "./shader";
import { frameSize, params, REF_EDGE, type Settings } from "./params";

export type Hist = { r: number[]; g: number[]; b: number[]; l: number[]; clip_low: number; clip_high: number; pixels: number };
// m: píxeles de pantalla por píxel de la vista previa; x0, y0: la esquina de la foto en el lienzo (desde arriba)
export type Cam = { m: number; x0: number; y0: number };
export type Box = [number, number, number, number];

const HIST_EDGE = 480;
const BG = [12 / 255, 13 / 255, 15 / 255];

export class Renderer {
  readonly gl: WebGL2RenderingContext;
  private prog: WebGLProgram;
  private pres: WebGLProgram;
  private tex: WebGLTexture[] = [];
  private dtex: WebGLTexture[] = [];
  private lutTex: WebGLTexture;
  private loc = new Map<string, WebGLUniformLocation | null>();
  private histFbo: WebGLFramebuffer;
  private histTex: WebGLTexture;
  private frameFbo: WebGLFramebuffer;
  private frameTex: WebGLTexture;
  private frameDims = [0, 0];
  private frameOk = false;
  w = 0;          // la vista previa (la textura)
  h = 0;
  fullW = 0;      // el RAW entero
  fullH = 0;
  ow = 0;         // la salida (girada y recortada) en píxeles de la vista previa
  oh = 0;
  detail: Box | null = null;            // el pedazo a resolución completa, en 0-1 de la foto
  clip = false;                         // en pantalla: marcar lo quemado y lo negro
  thumb: { px: Uint8Array; w: number; h: number } | null = null;

  constructor(readonly canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { antialias: false, premultipliedAlpha: false, preserveDrawingBuffer: true });
    if (!gl) throw new Error("Este equipo no tiene WebGL2: no se puede revelar en vivo.");
    this.gl = gl;
    this.pres = this.program(VERT, PRESENT);
    this.prog = this.program(VERT, FRAG);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    this.lutTex = gl.createTexture()!;
    this.histTex = gl.createTexture()!;
    this.histFbo = gl.createFramebuffer()!;
    this.frameTex = gl.createTexture()!;
    this.frameFbo = gl.createFramebuffer()!;
  }

  private program(vs: string, fs: string) {
    const gl = this.gl;
    const sh = (type: number, src: string) => {
      const s = gl.createShader(type)!;
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
      return s;
    };
    const p = gl.createProgram()!;
    gl.attachShader(p, sh(gl.VERTEX_SHADER, vs));
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs));
    gl.bindAttribLocation(p, 0, "pos");
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "programa");
    return p;
  }

  private u(name: string, p = this.prog) {
    const k = (p === this.prog ? "m:" : "p:") + name;
    if (!this.loc.has(k)) this.loc.set(k, this.gl.getUniformLocation(p, name));
    return this.loc.get(k)!;
  }

  private upload(data: ArrayBuffer, w: number, h: number, unit0: number) {
    const gl = this.gl, n = w * h * 4;
    return [0, 1].map((i) => {
      const t = gl.createTexture()!;
      gl.activeTexture(gl.TEXTURE0 + unit0 + i);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, new Uint16Array(data, i * n * 2, n));
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return t;
    });
  }

  // data: dos bloques RGBA float16 seguidos, como los manda /api/linear. fullW × fullH: el RAW entero.
  setImage(data: ArrayBuffer, w: number, h: number, fullW = w, fullH = h) {
    this.tex.forEach((t) => this.gl.deleteTexture(t));
    this.tex = this.upload(data, w, h, 0);
    this.w = this.ow = w;
    this.h = this.oh = h;
    this.fullW = fullW;
    this.fullH = fullH;
    this.clearDetail();
    this.frameOk = false;
  }

  // pincel corrector: reemplaza un pedazo de la vista previa (formato de /api/linear) en x, y
  patch(data: ArrayBuffer, w: number, h: number, x: number, y: number) {
    const gl = this.gl, n = w * h * 4;
    this.tex.forEach((t, i) => {
      gl.activeTexture(gl.TEXTURE0 + i);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texSubImage2D(gl.TEXTURE_2D, 0, x, y, w, h, gl.RGBA, gl.HALF_FLOAT, new Uint16Array(data, i * n * 2, n));
    });
    this.frameOk = false;
  }

  // el pedazo a resolución completa (formato de /api/detail) y dónde va en la foto
  setDetail(data: ArrayBuffer, w: number, h: number, box: Box) {
    this.dtex.forEach((t) => this.gl.deleteTexture(t));
    this.dtex = this.upload(data, w, h, 4);
    this.detail = box;
  }

  clearDetail() {
    this.dtex.forEach((t) => this.gl.deleteTexture(t));
    this.dtex = [];
    this.detail = null;
  }

  // píxeles del RAW por píxel de la vista previa
  get fullScale() { return this.w ? this.fullW / this.w : 1; }

  // la foto revelada que hay en la textura ya no vale (cambiaron los ajustes o la vista)
  invalidate() { this.frameOk = false; }

  resize(w: number, h: number) {
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
  }

  // tamaño de la salida de estos ajustes (cambia al recortar o girar)
  fit(s: Settings) {
    const f = frameSize(s, this.w, this.h);
    if (f.w !== this.ow || f.h !== this.oh) { this.ow = f.w; this.oh = f.h; this.frameOk = false; }
    return f;
  }

  private setUniforms(s: Settings) {
    const gl = this.gl, P = params(s);
    gl.useProgram(this.prog);
    const f = (n: string, v: number) => gl.uniform1f(this.u(n), v);
    const bo = (n: string, v: boolean) => gl.uniform1i(this.u(n), v ? 1 : 0);
    gl.uniform1i(this.u("tex0"), 0);
    gl.uniform1i(this.u("tex1"), 1);
    gl.uniform1i(this.u("lut"), 2);
    gl.uniform1i(this.u("dtex0"), 4);
    gl.uniform1i(this.u("dtex1"), 5);
    gl.uniform3fv(this.u("uBg"), BG);
    gl.uniform2f(this.u("uSize"), this.w, this.h);
    const fr = frameSize(s, this.w, this.h);
    gl.uniform2f(this.u("uFrame"), fr.w, fr.h);
    gl.uniform1i(this.u("uTurn"), P.turn);
    gl.uniform2f(this.u("uFlip"), P.flip[0], P.flip[1]);
    gl.uniform4f(this.u("uCrop"), P.crop[0], P.crop[1], P.crop[2], P.crop[3]);
    f("uScale", P.scale); f("uRot", P.rot); f("uVert", P.vert); f("uHoriz", P.horiz); f("uDist", P.dist);
    f("uCaR", P.caR); f("uCaB", P.caB); bo("uGeoIdent", P.geoIdent);
    gl.uniform3fv(this.u("uGain"), P.gain); f("uEv", P.ev);
    const c = P.cal;   // filas → columnas (GLSL)
    gl.uniformMatrix3fv(this.u("uCal"), false, [c[0][0], c[1][0], c[2][0], c[0][1], c[1][1], c[2][1], c[0][2], c[1][2], c[2][2]]);
    f("uLensV", P.lensV); f("uLensM", P.lensM);
    f("uNrC", P.nrC); f("uNrCd", P.nrCd); f("uNrL", P.nrL); f("uNrLd", P.nrLd);
    f("uSharp", P.sharp); f("uSharpMix", P.sharpMix); f("uSharpLim", P.sharpLim); f("uMask", P.mask);
    f("uTexture", P.texture); f("uClarity", P.clarity); f("uHaze", P.haze);
    f("uBp", P.bp); f("uWp", P.wp); f("uShadows", P.shadows); f("uHighlights", P.highlights);
    f("uContrast", P.contrast); f("uProfile", P.profile);
    gl.uniform4fv(this.u("uZones"), P.zones); gl.uniform3fv(this.u("uSplits"), P.splits);
    bo("uCurveRgb", P.curveRgb); bo("uCurveCh", P.curveCh);
    f("uSat", P.sat); f("uVib", P.vib);
    gl.uniform1fv(this.u("uHslH"), P.hslH); gl.uniform1fv(this.u("uHslS"), P.hslS); gl.uniform1fv(this.u("uHslL"), P.hslL);
    bo("uHslOn", P.hslOn); bo("uBw", P.bw); bo("uGradeOn", P.gradeOn);
    gl.uniform3fv(this.u("uGradeTint"), P.zonesGrade.flatMap((z) => z.tint));
    gl.uniform1fv(this.u("uGradeLum"), P.zonesGrade.map((z) => z.lum));
    f("uGradeSplit", P.gradeSplit); f("uGradeWidth", P.gradeWidth);
    f("uVig", P.vig); f("uVigMid", P.vigMid); f("uVigRound", P.vigRound); f("uVigFeather", P.vigFeather);
    f("uGrain", P.grain); f("uGrainSize", P.grainSize); f("uGrainRough", P.grainRough);
    f("uRefEdge", REF_EDGE);
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.lutTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, 256, 1, 0, gl.RGBA, gl.FLOAT, P.lut);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  }

  // a dónde va cada píxel del destino (w × h) en la salida: map = (u0, v0, du, dv)
  private setMap(w: number, h: number, map: number[], detail: boolean, clip = false) {
    const gl = this.gl;
    gl.uniform1i(this.u("uClip"), clip ? 1 : 0);
    gl.uniform2f(this.u("uOut"), w, h);
    gl.uniform4f(this.u("uMap"), map[0], map[1], map[2], map[3]);
    const on = detail && !!this.detail && this.dtex.length === 2;
    gl.uniform1i(this.u("uDetail"), on ? 1 : 0);
    if (on) {
      const d = this.detail!;
      gl.uniform4f(this.u("uRoi"), d[0], d[1], d[2], d[3]);
    }
  }

  private bindImage() {
    const gl = this.gl;
    this.tex.forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t); });
    this.dtex.forEach((t, i) => { gl.activeTexture(gl.TEXTURE4 + i); gl.bindTexture(gl.TEXTURE_2D, t); });
  }

  // Revela la salida entera en la textura de la foto (ow × oh), con «antes» a la izquierda de split.
  private renderFrame(after: Settings, before?: Settings, split = 0, clip = false) {
    const gl = this.gl, W = this.ow, H = this.oh;
    gl.activeTexture(gl.TEXTURE6);
    gl.bindTexture(gl.TEXTURE_2D, this.frameTex);
    if (this.frameDims[0] !== W || this.frameDims[1] !== H) {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      this.frameDims = [W, H];
    }
    gl.bindTexture(gl.TEXTURE_2D, null);                 // que no se lea y escriba a la vez
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.frameFbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.frameTex, 0);
    this.bindImage();
    gl.viewport(0, 0, W, H);
    const map = [0, 0, 1 / W, 1 / H];
    const cut = Math.round(W * split);
    if (before && cut > 0) {
      gl.enable(gl.SCISSOR_TEST);
      gl.scissor(0, 0, cut, H);
      this.setUniforms({ ...before, geometry: after.geometry });   // mismo encuadre a los dos lados
      this.setMap(W, H, map, false, clip);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.scissor(cut, 0, W - cut, H);
    }
    this.setUniforms(after);
    this.setMap(W, H, map, false, clip);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.disable(gl.SCISSOR_TEST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.activeTexture(gl.TEXTURE6);
    gl.bindTexture(gl.TEXTURE_2D, this.frameTex);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.bindTexture(gl.TEXTURE_2D, null);
    this.frameOk = true;
  }

  // Dibuja en la pantalla. split: x (0-1) donde termina «antes» (a la izquierda) y empieza «después».
  draw(after: Settings, cam: Cam, before?: Settings, split = 0) {
    if (!this.tex.length) return;
    const gl = this.gl;
    this.fit(after);
    const W = this.canvas.width, H = this.canvas.height;
    const iw = cam.m * this.ow, ih = cam.m * this.oh;
    const map = [-cam.x0 / iw, -cam.y0 / ih, 1 / iw, 1 / ih];
    if (cam.m <= 1.001) {
      // alejado: la foto revelada entera, achicada con mipmaps
      if (!this.frameOk) this.renderFrame(after, before, split, this.clip);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, W, H);
      gl.useProgram(this.pres);
      gl.activeTexture(gl.TEXTURE6);
      gl.bindTexture(gl.TEXTURE_2D, this.frameTex);
      gl.uniform1i(this.u("img", this.pres), 6);
      gl.uniform2f(this.u("uOut", this.pres), W, H);
      gl.uniform4f(this.u("uMap", this.pres), map[0], map[1], map[2], map[3]);
      gl.uniform3fv(this.u("uBg", this.pres), BG);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.bindTexture(gl.TEXTURE_2D, null);
      return;
    }
    // de cerca: cada píxel de pantalla revelado directo
    this.frameOk = false;
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, W, H);
    this.bindImage();
    const cut = Math.round(Math.min(Math.max(cam.x0 + split * iw, 0), W));
    if (before && cut > 0) {
      gl.enable(gl.SCISSOR_TEST);
      gl.scissor(0, 0, cut, H);
      this.setUniforms({ ...before, geometry: after.geometry });
      this.setMap(W, H, map, true, this.clip);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.scissor(cut, 0, W - cut, H);
    }
    this.setUniforms(after);
    this.setMap(W, H, map, true, this.clip);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.disable(gl.SCISSOR_TEST);
  }

  // Histograma de la imagen final, con una versión chica del mismo render (que queda como miniatura).
  histogram(s: Settings): Hist | null {
    if (!this.tex.length) return null;
    const gl = this.gl;
    const f = frameSize(s, this.w, this.h);
    const sc = Math.min(1, HIST_EDGE / Math.max(f.w, f.h));
    const w = Math.max(1, Math.round(f.w * sc)), h = Math.max(1, Math.round(f.h * sc));
    gl.activeTexture(gl.TEXTURE3);
    gl.bindTexture(gl.TEXTURE_2D, this.histTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.histFbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.histTex, 0);
    this.bindImage();
    gl.viewport(0, 0, w, h);
    this.setUniforms(s);
    this.setMap(w, h, [0, 0, 1 / w, 1 / h], false);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const px = new Uint8Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    this.thumb = { px, w, h };
    const r = new Array(256).fill(0), g = new Array(256).fill(0), b = new Array(256).fill(0), l = new Array(256).fill(0);
    let lo = 0, hi = 0;
    for (let i = 0; i < px.length; i += 4) {
      const R = px[i], G = px[i + 1], B = px[i + 2];
      r[R]++; g[G]++; b[B]++;
      l[Math.round(0.2126 * R + 0.7152 * G + 0.0722 * B)]++;
      if (R === 0 && G === 0 && B === 0) lo++;
      if (R === 255 || G === 255 || B === 255) hi++;
    }
    const n = w * h;
    return { r, g, b, l, clip_low: lo / n, clip_high: hi / n, pixels: n };
  }

  // La salida tal como la revela la GPU, a tamaño completo (para comparar con el motor). Filas de arriba abajo.
  pixels(s: Settings): Uint8Array {
    const gl = this.gl;
    this.fit(s);
    this.renderFrame(s);
    this.frameOk = false;                                   // tenía otros ajustes: que el visor vuelva a revelar
    const W = this.ow, H = this.oh;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.frameFbo);
    const px = new Uint8Array(W * H * 4);
    gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, px);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    const out = new Uint8Array(px.length);
    const row = W * 4;
    for (let y = 0; y < H; y++) out.set(px.subarray((H - 1 - y) * row, (H - y) * row), y * row);
    return out;
  }
}
