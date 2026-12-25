/* game_audit.js — meet de gevechtsregels van battle.html op het beslismoment.
   Instructeert resolveMove zelf, zodat afstand en toestand gelden ZÓALS de
   engine ze zag (nóg vóór knockback ze uit elkaar duwt).

  node tools/game_audit.js [battle.html]

Ter herinnering, de oude script-versie (gemeten 2026-12-25, commit 6e6d516^):
  schade-events 133, waarvan 133 op afstand > elk fysiek bereik (max 519 px),
  501 HP verliep terwijl de verdediger de guard-pose stond, 0 meter-bestedingen,
  KO's kwamen uit het script (A.hp = 0) niet uit de HP.
*/
const fs = require('fs'), vm = require('vm');
const target = process.argv[2] || 'experiments/battle_gevechtskern.html';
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
  classList: { toggle: noop, add: noop, remove: noop },
  set onclick(f) { this._c = f; }, get onclick() { return this._c; }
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
vm.runInContext(js.replace(/\nloop\(\);?/, '\n'), sandbox);

/* --- instructie op het beslismoment --- */
vm.runInContext(`
var LOGLINES = [];
(function () {
  var orig = log;
  log = function (t) { LOGLINES.push(String(t).replace(/<[^>]+>/g, '')); return orig(t); };
})();
var RAW = [];
(function () {
  if (typeof resolveMove !== 'function') { console.log('GEEN resolveMove — is dit de nieuwe engine?'); return; }
  var orig = resolveMove;
  resolveMove = function (f, o) {
    var m = f.act && f.act.m; if (!m) return orig(f, o);
    var before = o.hp;
    var r = orig(f, o);
    RAW.push({ moves: m.naam, team: f.side, d: Math.round(Math.abs(f.x - o.x)),
               reach: m.reach || 0, dmg: m.dmg || 0, chip: m.chip || 0,
               verlies: +(before - o.hp).toFixed(2), blok: !!o.blocking, proj: !!m.proj,
               werp: !!m.throw, overhead: !!m.overhead, doelLift: Math.round(o.lift),
               meter: Math.round(f.meter), kost: m.cost || 0 });
    return r;
  };
})();
`, sandbox);

const state = () => vm.runInContext(
  '({round, phase, aw:A.wins, bw:B.wins, ah:A.hp, bh:B.hp, am:A.meter, bm:B.meter, tm:Math.ceil(timer)})', sandbox);

let st = state();
const rounds = [];
for (let i = 0; i < 18000 && rafCb; i++) {
  nowMs += 16;
  try { rafCb(nowMs); } catch (e) { console.log('RUNTIME FOUT:', e.message); break; }
  const n = state();
  if (n.round !== st.round) rounds.push({ van: st.round, stand: Math.round(st.ah) + '/' + Math.round(st.bh), wins: st.aw + '-' + st.bw });
  st = n;
}
const RAW = vm.runInContext('RAW', sandbox);
const LOGS = vm.runInContext('LOGLINES', sandbox);
tel = (p) => LOGS.filter(l => l.indexOf(p) >= 0).length;

/* --- metrics --- */
const nah = RAW.filter(r => !r.proj);
/* een echte overtreding is SCHADE terwijl het bereik tekortkomt; een whiff is
   juist het bewijs dat de regel werkt */
const overtredingen = nah.filter(r => r.d > r.reach + 0.5 && r.verlies > (r.chip || 0) + 0.01);
const whiffDoorAfstand = nah.filter(r => r.d > r.reach + 0.5 && r.verlies === 0);
const geblokt = nah.filter(r => r.blok && !r.werp && !r.overhead);
const volleSchadeInBlok = geblokt.filter(r => r.verlies > r.chip + 0.01);
const whiff = RAW.filter(r => r.verlies === 0);
const superProbeer = RAW.filter(r => r.kost > 0);

console.log('=== GAME-AUDIT — ' + target + ' ===');
console.log('rondes gespeeld    :', rounds.length + 1, '| winstanden aan het end', st.aw + '-' + st.bw);
console.log('beslissingen       :', RAW.length, '(grond/projectiel)', '| projectiel-beslissingen', RAW.filter(r => r.proj).length);
console.log('CHECK: schade buiten het eigen bereik   :', overtredingen.length,
            overtredingen.length === 0 ? '✓ geen enkele' : '→ ' + overtredingen.slice(0, 3).map(r => r.moves + '@' + r.d + '/' + r.reach).join(', '));
console.log('     ...en correct geweigerd (whiff)    :', whiffDoorAfstand.length, 'aanvallen op te grote afstand');
console.log('CHECK: schade boven chip terwijl doel dekt :', volleSchadeInBlok.length,
            volleSchadeInBlok.length === 0 ? '✓ blok doet zijn werk' : '→ ' + volleSchadeInBlok.slice(0, 3).map(r => r.moves + ' -' + r.verlies + ' (chip ' + r.chip + ')').join(', '));
console.log('gerondeerde aanvallen (whiff/mist) :', whiff.length, '=', Math.round(100 * whiff.length / RAW.length) + '% van alle beslissingen');
console.log('super-beslissingen (meter-kost)    :', superProbeer.length, '| verbruikte meters', superProbeer.map(r => r.kost).reduce((a, b) => a + b, 0));
console.log('maximale afstand bij een gronde aanval :', Math.max.apply(null, nah.map(r => r.d)));
if (overtredingen.length) {
  console.log('  --> details van de buiten-bereik SCHADE:');
  for (const r of overtredingen.slice(0, 8)) {
    console.log('     %s team=%s d=%d reach=%d verlies=%s blok=%s werp=%s overhead=%s lift=%d',
                r.moves, r.team, r.d, r.reach, r.verlies, r.blok, r.werp, r.overhead, r.doelLift);
  }
}
console.log('treffer in de lucht ontweken           :', nah.filter(r => r.doelLift > 40 && r.verlies === 0).length);
const gem = RAW.filter(r => r.verlies > 0).reduce((a, r) => a + r.verlies, 0) / Math.max(1, RAW.filter(r => r.verlies > 0).length);
console.log('gemiddelde schade per treffer          :', gem.toFixed(1), 'HP');
console.log('\nmechanica-zichtbaar in de meldingen:');
console.log('  dektingen            :', tel('dekt'));
console.log('  misses op afstand    :', tel('mist — afstand'));
console.log('  misses: doel in lucht:', tel('mist — doel is in de lucht'));
console.log('  misses: niet in lucht:', tel('mist — niet in de lucht'));
console.log('  projectielen over    :', tel('springt eroverheen'));
console.log('  projectielen onder   :', tel('bukt eronderdoor'));
console.log('  super zonder meter   :', tel('heeft 50 meter nodig'));
console.log('  K.O.-rondes          :', tel('wint ronde'));
console.log('  match-winsten        :', tel('wint de match'));
console.log('\nronde-einde (HP op dat moment):');
for (const r of rounds.slice(0, 8)) console.log('  ronde %d → %s HP  stand %s', r.van, r.stand, r.wins);
