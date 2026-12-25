/* ritme_vergelijk.js — meet het ritme van de LIVE engine en zet het naast het
   origineel (inventory/origineel.json ← git c6c2056): seconden gevechtsfase per
   ronde, toegebrachte schade en aantal treffers. Geen aannames: de engine draait
   echt, de fases worden per frame getijdbouwd.
  node tools/ritme_vergelijk.js [battle.html]
*/
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = fs.readFileSync(path.join(__dirname, '..', process.argv[2] || 'experiments/battle_gevechtskern.html'), 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const man = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'gallery', 'manifest.json'), 'utf8'));
const O = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'inventory', 'origineel.json'), 'utf8'));
const noop = () => {};
function mkCtx() {
  return new Proxy({}, { get(t, k) {
    if (k === 'createLinearGradient') return () => ({ addColorStop: noop });
    if (k === 'measureText') return () => ({ width: 10 });
    if (k === 'canvas') return { width: 1024, height: 420 };
    return t[k] !== undefined ? t[k] : noop;
  }, set(t, k, v) { t[k] = v; return true; } });
}
function el() { return { getContext: mkCtx, style: {}, classList: { toggle: noop, add: noop, remove: noop }, width: 1024, height: 420, appendChild: noop }; }
const els = {}; let raf = null;
class I { constructor() { this.naturalWidth = 48; this.naturalHeight = 48; } set src(v) { this._s = v; if (this.onload) setImmediate(() => this.onload()); } get src() { return this._s; } }
const sb = { document: { getElementById: i => (els[i] = els[i] || el()), querySelectorAll: () => [], createElement: el, body: { appendChild: noop }, addEventListener: noop }, performance: { now: () => 0 }, requestAnimationFrame: cb => { raf = cb; }, Image: I, fetch: () => Promise.resolve({ json: () => man }), localStorage: { getItem: () => null, setItem: noop }, console };
sb.window = sb;
vm.createContext(sb); vm.runInContext(js, sb);

(async () => {
  await new Promise(r => setTimeout(r, 40));
  let fase = vm.runInContext('phase', sb), prevHp = vm.runInContext('A.hp + B.hp', sb);
  const ronden = []; let hok = { t: 0, hp: 0, slagen: 0 };
  let totaal = 0, treffers = 0, beslissingen = 0;
  for (let i = 0; i < 18000 && raf; i++) {
    raf(i * 16);
    const p = vm.runInContext('phase', sb);
    const hp = vm.runInContext('A.hp + B.hp', sb);
    const d = Math.max(0, prevHp - hp);
    if (p === 'fight') {
      hok.t += 16; hok.hp += d;
      totaal += 16;
      if (d > 0) { treffers++; hok.slagen++; }
    }
    if (p !== 'fight' && fase === 'fight') { ronden.push({ ...hok }); hok = { t: 0, hp: 0, slagen: 0 }; }
    fase = p; prevHp = hp;
  }
  const kl = ronden.filter(r => r.t > 500);
  const gem = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0;
  const seconden = gem(kl.map(r => r.t)) / 1000;
  const schade = gem(kl.map(r => r.hp));
  const slagen = gem(kl.map(r => r.slagen));
  const or = O.ronde;
  console.log('=== RITME: LIVE-ENGINE vs ORIGINEEL (git c6c2056) ===');
  console.log('rondes gemeten        :', kl.length, 'van', ronden.length);
  console.log('gevechtstijd per ronde: ' + seconden.toFixed(1) + ' s   (origineel ' + (or.duur_ms / 1000).toFixed(1) + ' s, incl. loop-/pose-stappen)');
  console.log('schade per ronde      : ' + schade.toFixed(1) + ' HP  (origineel ' + or.schade + ' HP in 18 stappen)');
  console.log('treffers per ronde    : ' + slagen.toFixed(1) + '      (origineel ' + O['aanval_stappen'] + ' aanval-stappen)');
  console.log('schade per treffer    : ' + (schade / slagen).toFixed(1) + ' HP  (origineel ' + (or.schade / O['aanval_stappen']).toFixed(1) + ' HP)');
  console.log('totale gevechtstijd   : %s s in deze run', (totaal / 1000).toFixed(1));
  console.log('schade/snelheid       : %s HP/s  (origineel %s HP/s)', (schade / seconden).toFixed(2), (or.schade / (or.duur_ms / 1000)).toFixed(2));
})();
