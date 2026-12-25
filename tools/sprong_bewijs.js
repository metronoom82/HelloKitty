/* sprong_bewijs.js — plakt de gelabelde sprong-frames aan elkaar, met de TRUE
   engine-data: elke drawImg-aanroep van de demo wordt gevangen (x, y, bron) en
   naast de OLD rendering gezet (y altijd = FLOOR). Dus dit is geen nagebootste
   lay-out maar een vastlegging van wat de demo zelf tekent.
  node tools/sprong_bewijs.js && python3 tools/sprong_bewijs.py
*/
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(__dirname + '/../battle.html', 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const man = JSON.parse(fs.readFileSync(__dirname + '/../gallery/manifest.json', 'utf8'));
const noop = () => {};
function mkCtx() {
  return new Proxy({}, {
    get(t, k) {
      if (k === 'createLinearGradient') return () => ({ addColorStop: noop });
      if (k === 'measureText') return () => ({ width: 10 });
      if (k === 'canvas') return { width: 1024, height: 420 };
      return t[k] !== undefined ? t[k] : noop;
    },
    set(t, k, v) { t[k] = v; return true; }
  });
}
function el() { return { getContext: mkCtx, style: {}, dataset: {}, textContent: '', innerHTML: '', classList: { toggle: noop, add: noop, remove: noop }, width: 1024, height: 420, appendChild: noop }; }
const els = {}; let raf = null;
class I { constructor() { this.naturalWidth = 48; this.naturalHeight = 48; } set src(v) { this._s = v; if (this.onload) setImmediate(() => this.onload()); } get src() { return this._s; } }
const sb = {
  document: { getElementById: i => (els[i] = els[i] || el()), querySelectorAll: () => [], createElement: el, body: { appendChild: noop }, addEventListener: noop },
  performance: { now: () => 0 }, requestAnimationFrame: cb => { raf = cb; }, Image: I,
  fetch: () => Promise.resolve({ json: () => man }), localStorage: { getItem: () => null, setItem: noop }, console
};
sb.window = sb;
vm.createContext(sb);
vm.runInContext(js, sb);

/* vang ALLES wat door drawImg gaat, met de fighter-staat op dat moment */
vm.runInContext(`
var VAST = [];
(function () {
  var orig = drawImg;
  drawImg = function (im, x, y, face, alpha, sc) {
    if (sc === SPRITE_SCALE) VAST.push({ x: x, y: y, src: im && im.src, face: face, liftA: A.lift || 0, liftB: B.lift || 0 });
    return orig.apply(null, arguments);
  };
})();
`, sb);

(async () => {
  await new Promise(r => setTimeout(r, 40));
  const FLOOR = vm.runInContext('FLOOR', sb);
  const reeks = []; let leeg = 0;
  for (let i = 0; i < 9000 && raf; i++) {
    vm.runInContext('VAST = []', sb);
    raf(i * 16);
    const omhoog = vm.runInContext('VAST', sb).filter(v => v.y < FLOOR - 2);
    if (omhoog.length) {
      const v = omhoog[0];
      reeks.push({ x: Math.round(v.x), y: Math.round(v.y),
                   bron: String(v.src).split('/').pop().replace('.png', ''),
                   lift: Math.round(FLOOR - v.y) });
      leeg = 0;
    } else if (reeks.length) {
      if (++leeg > 6) break;             /* boog compleet */
      reeks.push(null);                  /* gap: landing/vertraging */
    }
    if (reeks.length > 120) break;
  }
  reeks.forEach((r, i) => { if (r) r.i = i; });
  fs.writeFileSync('/tmp/sprong.json', JSON.stringify({ FLOOR, n: reeks.length, frames: reeks }, null, 1));
  console.log('lucht-frames gevangen:', reeks.length, '| FLOOR', FLOOR);
  if (reeks.length) console.log('eerste:', JSON.stringify(reeks[0]), '| hoogste:', JSON.stringify(reeks.filter(Boolean).reduce((a, b) => b.lift > a.lift ? b : a)));
})();
