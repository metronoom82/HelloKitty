/* jump_proef.js — bewijs dat de sprong-arc werkt: lift monsters per lucht-stap.
   Drift de engine uit battle.html in dezelfde stub-harness als battle_rok.js. */
const fs = require('fs'), vm = require('vm');
const target = process.argv[2] || 'battle.html';
const html = fs.readFileSync(__dirname + '/../' + target, 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const manifest = JSON.parse(fs.readFileSync(__dirname + '/../gallery/manifest.json', 'utf8'));
const noop = () => {};
const ctxStub = new Proxy({}, {
  get(t, k) {
    if (k === 'createLinearGradient') return () => ({ addColorStop: noop });
    if (k === 'canvas') return { width: 1024, height: 420 };
    return t[k] !== undefined ? t[k] : noop;
  },
  set(t, k, v) { t[k] = v; return true; }
});
const elStub = () => ({
  getContext: () => ctxStub, style: {}, dataset: {}, textContent: '', innerHTML: '',
  classList: { toggle: noop, add: noop, remove: noop }
});
const els = {};
let rafCb = null, nowMs = 0;
class ImageStub { constructor() { this.naturalWidth = 48; this.naturalHeight = 48; } set src(v) { this._s = v; } get src() { return this._s; } }
const sandbox = {
  document: { getElementById: id => (els[id] = els[id] || elStub()), querySelectorAll: () => [] },
  performance: { now: () => nowMs },
  requestAnimationFrame: cb => { rafCb = cb; },
  Image: ImageStub,
  fetch: () => Promise.resolve({ json: () => manifest }),
  console
};
vm.createContext(sandbox);
vm.runInContext(js, sandbox);

const peek = () => vm.runInContext(
  '({label:(script[si]||{}).label, keyA:A.anim&&A.anim.key, keyB:B.anim&&B.anim.key,' +
  ' liftA:A.lift, liftB:B.lift, floor:FLOOR, dur:(script[si]||{}).dur, stepT:stepT,' +
  ' frameA: (function(){var im=curFrame(A); return im?im.src||"?":"geen";})(),' +
  ' frameB: (function(){var im=curFrame(B); return im?im.src||"?":"geen";})()})', sandbox);

let monster = [], inLucht = 0, maxLift = 0, framesLaatst = null;
(async () => {
  await new Promise(r => setTimeout(r, 20));
  for (let i = 0; i < 9000 && rafCb; i++) {
    nowMs += 16;
    try { rafCb(nowMs); } catch (e) { console.log('RUNTIME FOUT:', e.message); break; }
    const p = peek();
    const air = p.keyA === 'air' ? 'A' : (p.keyB === 'air' ? 'B' : null);
    if (air) {
      inLucht++;
      const lift = air === 'A' ? p.liftA : p.liftB;
      maxLift = Math.max(maxLift, lift);
      monster.push({ stap: p.label, t: Math.round(p.stepT), lift: Math.round(lift),
                     fr: String(p.frameA).slice(-24) });
    }
  }
  /* per lucht-stap: tilt-reeks samenbrengen */
  const stappen = {};
  for (const m of monster) (stappen[m.stap] = stappen[m.stap] || []).push(m.lift);
  console.log('lucht-monsters :', monster.length, '| stappen:', Object.keys(stappen).length);
  for (const [label, L] of Object.entries(stappen)) {
    console.log('  ' + label.padEnd(42) + ' lift: begin ' + L[0] + ' … piek ' +
                Math.max.apply(null, L) + ' … einde ' + L[L.length - 1] +
                '  (' + L.length + ' monsters)');
  }
  console.log('maximale lift  :', Math.round(maxLift), 'px (vloer FLOOR =', peek().floor + ')');
  /* landing: de laatste lift moet ~0 zijn en de pose de landings-frame */
  const laatste = monster[monster.length - 1];
  console.log('laatste monster:', laatste);
})();
