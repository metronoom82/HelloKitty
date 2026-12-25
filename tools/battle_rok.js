/* battle_rok.js — headless rooktest voor battle.html.
   De stub is BEWUST streng: elke ctx-aanroep wordt getoetst op een eindig getal
   en tegen de echte Canvas2D-methodelijst, en beelden vuren hun onload af zodat
   het tekenpad WERKELIJK loopt. De vorige versie liet images nooit laden, dus
   `im.ok` bleef ongedefinieerd en render() tekende stilletjes niets — "0 fouten"
   gold daardoor alleen de stap-logica.

  node tools/battle_rok.js [battle.html]
*/
const fs = require('fs'), vm = require('vm');
const target = process.argv[2] || 'battle.html';
const html = fs.readFileSync(__dirname + '/../' + target, 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const manifest = JSON.parse(fs.readFileSync(__dirname + '/../gallery/manifest.json', 'utf8'));
console.log('rooktest doel:', target);

/* members van CanvasRenderingContext2D die in browsers bestaan */
const METHODEN = new Set(['save', 'restore', 'translate', 'scale', 'rotate', 'transform', 'setTransform',
  'resetTransform', 'getTransform', 'beginPath', 'closePath', 'moveTo', 'lineTo', 'quadraticCurveTo',
  'bezierCurveTo', 'arcTo', 'rect', 'roundRect', 'ellipse', 'arc', 'clip', 'fill', 'stroke',
  'fillRect', 'strokeRect', 'clearRect', 'fillText', 'strokeText', 'measureText', 'drawImage',
  'createLinearGradient', 'createRadialGradient', 'createPattern', 'setLineDash', 'getLineDash',
  'isPointInPath', 'isPointInStroke', 'putImageData', 'getImageData', 'createImageData',
  'getContextAttributes', 'drawFocusIfNeeded', 'reset']);
const EIGENSCHAPPEN = new Set(['fillStyle', 'strokeStyle', 'lineWidth', 'lineCap', 'lineJoin',
  'miterLimit', 'lineDashOffset', 'globalAlpha', 'globalCompositeOperation', 'filter', 'font',
  'textAlign', 'textBaseline', 'direction', 'letterSpacing', 'wordSpacing', 'textRendering',
  'shadowBlur', 'shadowColor', 'shadowOffsetX', 'shadowOffsetY', 'imageSmoothingEnabled',
  'canvas', 'mozImageSmoothingEnabled', 'webkitImageSmoothingEnabled']);

const telling = { calls: {}, NaN: [], onbekend: [], drawImage: 0, fillText: 0, frame: [] };

/* De engine tekent via translate()/scale(); een ruwe drawImage-log is dus waardeloos.
   Deze mini-transformatiebijhouder rekent each aanroep om naar absolute canvas-pixels,
   zodat we kunnen controleren waar een sprite WERKELIJK komt te staan. */
const tf = { x: 0, y: 0, sx: 1, sy: 1 };
const tfStack = [];
function absolut(e) {
  return { x: tf.x + e[0] * tf.sx, y: tf.y + e[1] * tf.sy,
           w: (e.length >= 5 ? e[e.length - 2] : 1) * tf.sx,
           h: (e.length >= 5 ? e[e.length - 1] : 1) * tf.sy, sx: tf.sx, sy: tf.sy };
}

function gradient() { return { addColorStop: (p, c) => { if (!Number.isFinite(p)) telling.NaN.push('addColorStop positie'); } }; }

function mkCtx() {
  const state = {};
  return new Proxy(state, {
    get(t, k) {
      if (k === 'canvas') return { width: 1024, height: 420 };
      if (k === 'measureText') return () => ({ width: 10 });
      if (METHODEN.has(k)) {
        return (...a) => {
          telling.calls[k] = (telling.calls[k] || 0) + 1;
          if (k === 'save') tfStack.push({ ...tf });
          else if (k === 'restore') { const p = tfStack.pop(); if (p) Object.assign(tf, p); }
          else if (k === 'translate') {
            if (!Number.isFinite(a[0]) || !Number.isFinite(a[1])) telling.NaN.push('translate(' + a + ')');
            else { tf.x += a[0] * tf.sx; tf.y += a[1] * tf.sy; }
          } else if (k === 'scale') {
            if (!Number.isFinite(a[0]) || !Number.isFinite(a[1])) telling.NaN.push('scale(' + a + ')');
            else { tf.sx *= a[0]; tf.sy *= a[1]; }
          } else if (k === 'setTransform' || k === 'transform') {
            tf.x = a[4] || 0; tf.y = a[5] || 0; tf.sx = a[0] || 1; tf.sy = a[3] || 1;
          } else if (k === 'resetTransform') { tf.x = tf.y = 0; tf.sx = tf.sy = 1; }
          else if (k === 'drawImage') { telling.drawImage++; telling.frame.push(absolut(a)); }
          else if (k === 'fillText') telling.fillText++;
          for (const v of a) {
            if (typeof v === 'number' && !Number.isFinite(v)) {
              if (telling.NaN.length < 12) telling.NaN.push(k + '(' + a.map(String).join(',') + ')');
              break;
            }
          }
          return k === 'createLinearGradient' || k === 'createRadialGradient' ? gradient() : undefined;
        };
      }
      if (EIGENSCHAPPEN.has(k)) return t[k];
      if (typeof k === 'symbol') return undefined;
      if (telling.onbekend.length < 12) telling.onbekend.push('ctx.' + String(k));
      return undefined;
    },
    set(t, k, v) {
      if (!EIGENSCHAPPEN.has(k) && typeof k === 'string' && telling.onbekend.length < 12) {
        telling.onbekend.push('ctx.' + String(k) + ' =');
      }
      t[k] = v; return true;
    }
  });
}

const noop = () => {};
function elStub(tag) {
  const el = {
    tagName: (tag || 'div').toUpperCase(), style: {}, dataset: {}, textContent: '', innerHTML: '',
    width: 1024, height: 420, appendChild: noop, removeChild: noop,
    getContext: () => (el._ctx || (el._ctx = mkCtx())),
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 1024, height: 420 })
  };
  el.classList = { toggle: noop, add: noop, remove: noop, contains: () => false };
  return el;
}
const els = {};
let rafCb = null, nowMs = 0;
class ImageStub {
  constructor() { this.naturalWidth = 48; this.naturalHeight = 48; this.complete = false; }
  set src(v) {
    this._s = v;
    this.naturalWidth = 48; this.naturalHeight = 48;
    /* echte browsers laden asynchroon; hier vuren we onload af, anders blijft
       im.ok ongedefinieerd en wordt er in de rooktest niets getekend */
    if (typeof this.onload === 'function') setImmediate(() => this.onload());
    this.complete = true;
  }
  get src() { return this._s; }
}
const sandbox = {
  document: {
    getElementById: id => (els[id] = els[id] || elStub('canvas')),
    querySelectorAll: () => [],
    createElement: elStub,
    body: { appendChild: noop },
    addEventListener: noop
  },
  window: {}, localStorage: { getItem: () => null, setItem: noop },
  performance: { now: () => nowMs },
  requestAnimationFrame: cb => { rafCb = cb; },
  Image: ImageStub,
  fetch: url => Promise.resolve({ json: () => manifest }),
  console
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(js, sandbox);

/* Tekenaanroepen op bron-niveau vastleggen: drawImg() is dé route waar elke
   sprite doorheen gaat, dus dit is betrouwbaarder dan based op afmetingen raden
   welke rechthoek een vechter is (in deze stub is élk beeld 48×48). */
vm.runInContext(`
var TEKEND = [];
(function () {
  if (typeof drawImg !== 'function') { console.log('GEEN drawImg — tekenpad niet getest'); return; }
  var orig = drawImg;
  drawImg = function (im, x, y, face, alpha, sc) {
    TEKEND.push({ x: x, y: y, sc: sc || SPRITE_SCALE, ok: !!(im && im.ok),
                  nw: im ? im.naturalWidth : 0, nh: im ? im.naturalHeight : 0 });
    return orig.apply(null, arguments);
  };
})();
var VVLOOR = FLOOR, VSPR = SPRITE_SCALE;
`, sandbox);

/* Deze harness draait op BEIDE varianzen: de originele demo (rondescenario,
   git c6c2056) en het losse engine-experiment in experiments/. Het origineel heeft
   geen phase/label/timer — dus elke veldafvraging is typeof-bewaking. */
const HAS_ENGINE = /\bfunction resolveMove\b/.test(js);
const peek = () => vm.runInContext(`({
  ronde: typeof round !== 'undefined' ? round : null,
  fase:  typeof phase !== 'undefined' ? phase : (typeof si !== 'undefined' ? 'stap ' + si : '-'),
  hpA: A.hp, hpB: B.hp, mA: Math.round(A.meter), mB: Math.round(B.meter),
  xA: Math.round(A.x), xB: Math.round(B.x),
  proj: typeof projectiles !== 'undefined' ? projectiles.length : 0,
  vonk: typeof sparks !== 'undefined' ? sparks.length : 0,
  label: typeof label !== 'undefined' ? label : (typeof script !== 'undefined' && script[si] ? script[si].label : ''),
  timer: typeof timer !== 'undefined' ? Math.ceil(timer) : null,
  combo: typeof A.combo !== 'undefined' ? Math.max(A.combo, B.combo) : 0,
  la: A.lift || 0, lb: B.lift || 0, fl: FLOOR, spr: SPRITE_SCALE,
  geladen: Object.keys(imgCache).length, mist: missing.length })`, sandbox);

(async () => {
  await new Promise(r => setTimeout(r, 40));            // onload-golf laten landen
  const seen = new Set(); let errors = 0, frames = 0, eerste = null;
  const tk = { frames: 0, twee: 0, xFout: 0, yFout: 0, lucht: 0, maxLift: 0, nietOK: 0, geen: 0 };
  for (let i = 0; i < 9000 && rafCb; i++) {
    nowMs += 16; frames++;
    vm.runInContext('TEKEND = []', sandbox);
    try { rafCb(nowMs); } catch (e) {
      if (errors++ === 0) { eerste = e; console.log('RUNTIME FOUT:', e.message, '\n   ', (e.stack || '').split('\n')[1]); }
    }
    const p = peek();
    /* teken-invarianties: beide vechters, op de engine-eigen coördinaten */
    const chars = vm.runInContext('TEKEND', sandbox).filter(t => Math.abs(t.sc - p.spr) < 0.001);
    if (chars.length) {
      tk.frames++;
      if (chars.length >= 2) tk.twee++; else tk.geen++;
      for (const c of chars) {
        if (!c.ok) tk.nietOK++;
        const dx = Math.min(Math.abs(c.x - p.xA), Math.abs(c.x - p.xB));
        if (dx > 1.5) tk.xFout++;
        const lifts = [p.fl - p.la, p.fl - p.lb];
        if (Math.min(Math.abs(c.y - lifts[0]), Math.abs(c.y - lifts[1])) > 1.5) tk.yFout++;
        if (c.y < p.fl - 6) { tk.lucht++; tk.maxLift = Math.max(tk.maxLift, p.fl - c.y); }
      }
    }
    if (p.label) seen.add(String(p.label));
    if (i % 1200 === 0) {
      const pad = (v, n) => String(v).padStart(n);
      console.log('t=' + pad((i * 16 / 1000) | 0, 4) + 's  ronde=' + String(p.ronde).padStart(3) + '  fase=' + String(p.fase).padEnd(6) +
        '  HP ' + pad(Math.round(p.hpA), 3) + '/' + pad(Math.round(p.hpB), 3) + '  meter ' + pad(p.mA, 3) + '/' + pad(p.mB, 3) +
        '  x=' + pad(p.xA, 4) + '/' + pad(p.xB, 4) + '  combo=' + p.combo + '  wins=' + p.wins);
    }
  }
  const p = peek();
  console.log('\n=== ROOKTEST ===');
  console.log('frames gedraaid :', frames);
  console.log('runtime-fouten  :', errors, eerste ? '(eerste: ' + eerste.message + ')' : '');
  console.log('rondes          :', p.ronde, '| fase', p.fase);
  console.log('labels gezien   :', seen.size);
  console.log('sprites geladen :', p.geladen, "| ontbrekende id's:", p.mist);
  console.log('einde-stand     : HP %d/%d - pos %d/%d - timer %s', Math.round(p.hpA), Math.round(p.hpB), p.xA, p.xB, p.timer);
  console.log('\n=== TEKENPAD (was in de vorige versie nooit getest) ===');
  console.log('drawImage       :', telling.drawImage, 'aanroepen');
  console.log('fillText        :', telling.fillText, 'aanroepen');
  console.log('NaN/Oneindig    :', telling.NaN.length ? telling.NaN.slice(0, 6) : 'geen');
  console.log('Onbekend ctx-lid:', telling.onbekend.length ? telling.onbekend.slice(0, 6) : 'geen');
  console.log('\n=== TEKEN-INVARIANTIES (where de sprites echt landen) ===');
  console.log('frames met sprites :', tk.frames, '| daarvan beide vechters:', tk.twee, '| maar één:', tk.geen);
  console.log('x-afwijking > 1,5px:', tk.xFout, '| y-afwijking > 1,5px:', tk.yFout);
  console.log('on-geladen beelden :', tk.nietOK);
  console.log('frames in de lucht :', tk.lucht, '| hoogst getekende lift:', Math.round(tk.maxLift), 'px');
  console.log('\ngetoonde moves:');
  for (const l of [...seen].sort()) console.log('   ·', l);
  process.exitCode = errors || telling.NaN.length || telling.onbekend.length ? 1 : 0;
})();
