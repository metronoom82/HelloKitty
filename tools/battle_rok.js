/* Headless rooktest voor gallery/battle.html — stub DOM/canvas, drive de engine. */
const fs = require('fs'), vm = require('vm');
const target = process.argv[2] || 'battle.html';   // root-standalone of gallery-versie
const html = fs.readFileSync(__dirname + '/../' + target, 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const manifest = JSON.parse(fs.readFileSync(__dirname + '/../gallery/manifest.json', 'utf8'));
console.log('rooktest doel:', target);

const noop = () => {};
const ctxStub = new Proxy({}, {
  get(t, k) {
    if (k === 'createLinearGradient') return () => ({ addColorStop: noop });
    if (k === 'canvas') return { width: 1024, height: 420 };
    if (typeof k === 'string' && !(k in t)) return t[k] !== undefined ? t[k] : noop;
    return t[k];
  },
  set(t, k, v) { t[k] = v; return true; }
});
const elStub = () => ({
  getContext: () => ctxStub, style: {}, dataset: {}, textContent: '',
  innerHTML: '', classList: { toggle: noop, add: noop, remove: noop },
  set onclick(f) { this._c = f; }, get onclick() { return this._c; }
});
const els = {};
let rafCb = null;
class ImageStub {
  constructor() { this.naturalWidth = 48; this.naturalHeight = 48; }
  set src(v) { this._s = v; } get src() { return this._s; }
}
const sandbox = {
  document: {
    getElementById: id => (els[id] = els[id] || elStub()),
    querySelectorAll: () => []
  },
  performance: { now: () => nowMs },
  requestAnimationFrame: cb => { rafCb = cb; },
  Image: ImageStub,
  fetch: url => Promise.resolve({ json: () => manifest }),
  console
};
let nowMs = 0;
vm.createContext(sandbox);
vm.runInContext(js, sandbox);

const peek = () => vm.runInContext(
  '({round, phase, hpA: A.hp, hpB: B.hp, mA: Math.round(A.meter), mB: Math.round(B.meter), ' +
  'xA: Math.round(A.x), xB: Math.round(B.x), proj: projectiles.length, sparks: sparks.length, ' +
  'wins: A.wins + "-" + B.wins, label: label, tm: Math.ceil(timer), ' +
  'combo: Math.max(A.combo, B.combo), ' +
  'loaded: Object.keys(imgCache).length, miss: missing.length})', sandbox);

(async () => {
  await new Promise(r => setTimeout(r, 20));           // fetch-ketting laten landen
  const seen = new Set(); let errors = 0, frames = 0;
  for (let i = 0; i < 9000 && rafCb; i++) {            // ~9000 frames @16ms = 144s spel
    nowMs += 16; frames++;
    try { rafCb(nowMs); } catch (e) { if (errors++ === 0) console.log('RUNTIME FOUT:', e.message, e.stack.split('\n')[1]); }
    const p = peek();
    if (p.label) seen.add(p.label);
    if (i % 900 === 0) {
      const pad = (v, n) => String(v).padStart(n);
      console.log('t=' + pad((i * 16 / 1000) | 0, 4) + 's  ronde=' + pad(p.round, 3) + '  stap=' + pad(p.si + 1, 2) + '/' + p.len +
        '  HP ' + pad(p.hpA, 3) + '/' + pad(p.hpB, 3) + '  meter ' + pad(p.mA, 3) + '/' + pad(p.mB, 3) +
        '  x=' + pad(p.xA, 4) + '/' + pad(p.xB, 4) + '  proj=' + p.proj + '  fase=' + p.phase +
        '  timer=' + pad(p.tm, 2) + '  wins=' + p.wins + '  labels=' + seen.size);
    }
  }
  const p = peek();
  console.log('\n=== ROOKTEST ===');
  console.log('frames gedraaid :', frames);
  console.log('runtime-fouten  :', errors);
  console.log('rondes doorlopen:', p.round);
  console.log('labels gezien   :', seen.size);
  console.log('sprites geladen :', p.loaded, '| ontbrekende id\'s:', p.miss);
  console.log('einde-stand     : HP %d/%d · pos %d/%d · wins %s · timer %d · fase %s',
              p.hpA, p.hpB, p.xA, p.xB, p.wins, p.tm, p.phase);
  console.log('\ngetoonde moves:');
  for (const l of [...seen].sort()) console.log('   ·', l);
})();
