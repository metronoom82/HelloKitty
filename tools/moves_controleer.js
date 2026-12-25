/* moves_controleer.js — bewijst dat de mechanica-weerwaarden het origineel zijn.
   Vergelijkt MOVES uit battle.html met inventory/origineel.json (uit git c6c2056),
   en de engine-kentallen met de regeltjes uit het oude step(). Elke regel drukt
   af wat het origineel voorschreef en wat er nu staat; een afwijking geeft exit 1.

  node tools/moves_controleer.js [battle.html]
*/
const fs = require('fs'), path = require('path'), vm = require('vm');
const target = process.argv[2] || 'experiments/battle_gevechtskern.html';
const html = fs.readFileSync(path.join(__dirname, '..', target), 'utf8');
const O = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'inventory', 'origineel.json'), 'utf8'));
const C = O.constantes;

/* MOVES uit de sandbox halen: betrouwbader dan regex op de brontekst */
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];
const noop = () => {};
function mkCtx() {
  return new Proxy({}, {
    get(t, k) {
      if (k === 'createLinearGradient') return () => ({ addColorStop: noop });
      if (k === 'measureText') return () => ({ width: 10 });
      if (k === 'canvas') return { width: 1024, height: 420 };
      return t[k] !== undefined ? t[k] : noop;
    }, set(t, k, v) { t[k] = v; return true; }
  });
}
function el() { return { getContext: mkCtx, style: {}, classList: { toggle: noop, add: noop, remove: noop }, width: 1024, height: 420, appendChild: noop }; }
const els = {};
class Img { constructor() { this.naturalWidth = 48; this.naturalHeight = 48; } set src(v) { this._s = v; } get src() { return this._s; } }
const sb = { document: { getElementById: i => (els[i] = els[i] || el()), querySelectorAll: () => [], createElement: el, body: { appendChild: noop }, addEventListener: noop }, performance: { now: () => 0 }, requestAnimationFrame: noop, Image: Img, fetch: () => Promise.resolve({ json: () => ({}) }), localStorage: { getItem: () => null, setItem: noop }, console };
sb.window = sb;
vm.createContext(sb);
vm.runInContext(js, sb);
const MOVES = vm.runInContext('MOVES', sb);

let fout = 0, kont = 0, ok = 0;
function test(beschr, heb, verwachte, eenheid) {
  const gelijk = typeof verwachte === 'number' ? Math.abs(heb - verwachte) < 0.051 : heb === verwachte;
  if (gelijk) ok++;
  else { fout++; console.log('   ✗ ' + beschr + ': ' + heb + (eenheid || '') + ' — origineel ' + verwachte + (eenheid || '')); }
  return gelijk;
}

console.log('=== MOVES TEGEN HET ORIGINEEL (inventory/origineel.json ← git c6c2056) ===');
for (const [key, rec] of Object.entries(O.moves)) {
  const m = MOVES[key];
  if (!m) { console.log('   ✗ move ontbreekt in MOVES: ' + key); fout++; continue; }
  const teams = Object.keys(rec.per_team);
  const stuk = [];
  for (const t of teams) {
    const p = rec.per_team[t];
    stuk.push('dur ' + m.start + '+' + (m.active || 0) + '+' + m.rec + '=' + (m.start + (m.active || 0) + m.rec) + '/' + p.dur +
      ' · dmg ' + m.dmg + '/' + p.dmg +
      ' · gain ' + m.gain + '/' + Math.round(p.dmg * 1.1 * 10) / 10 +
      (p.move ? ' · px ' + Math.abs(p.move[0]) + ',' + Math.abs(p.move[1]) : '') +
      (p.fx ? ' · fx ' + p.fx : '') + ' · reageert ' + p.defensie);
    test(key + ' [' + t + '] som start+active+rec = dur', m.start + (m.active || 0) + m.rec, p.dur, ' ms');
    test(key + ' [' + t + '] start = contact*dur', m.start, Math.round(p.contact * p.dur), ' ms');
    test(key + ' [' + t + '] schade', m.dmg, p.dmg, ' HP');
    test(key + ' [' + t + '] meter-winst = dmg*1,1', m.gain, Math.round(p.dmg * 1.1 * 10) / 10, '');
    if (p.move) {
      const att = t === 'a' ? p.move[0] : p.move[1], def = t === 'a' ? p.move[1] : p.move[0];
      const mv = (t === 'b' && m.teamB) ? m.teamB : (t === 'a' && m.teamA ? m.teamA : m);
      test(key + ' [' + t + '] aanvaller-px', Math.abs(mv.adv), Math.abs(att), ' px');
      test(key + ' [' + t + '] verdediger-px', Math.abs(mv.kbv || m.kbv), Math.abs(def), ' px');
    }
    if (p.fx) test(key + ' [' + t + '] fonkel-naam', (m.teamB && t === 'b') ? m.teamB.fx : m.fx, p.fx, '');
    const mvR = (t === 'b' && m.teamB) ? m.teamB : (t === 'a' && m.teamA ? m.teamA : m);
    test(key + ' [' + t + '] reactie-animatie', mvR.react || m.react, p.defensie, '');
  }
  console.log(' ✓ ' + key.padEnd(10) + ' ' + stuk[0] + (stuk.length > 1 ? '   |   ' + stuk[1] : ''));
  kont++;
}

console.log('\n=== ENGINE-KENTallen TEGEN HET OUDE step() ===');
const esc = x => String(x).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const codes = [
  ['startposities A.x = ' + C.start_x[0] + ' / B.x = ' + C.start_x[1], new RegExp('A\\.x = ' + C.start_x[0] + '; B\\.x = ' + C.start_x[1]), 'x ' + C.start_x.join('/')],
  ['sprongboog met H = ' + C.sprong_H, new RegExp('4 \\* ' + C.sprong_H + ' \\* p \\* \\(1 - p\\)'), '4*' + C.sprong_H],
  ['projectiel-snelheid vx = ' + C.proj_vx, new RegExp('vx: f\\.face \\* ' + esc(C.proj_vx)), C.proj_vx],
  ['projectiel-hoogte y = ' + C.proj_y, new RegExp('y: ' + esc(C.proj_y) + ','), C.proj_y],
  ['projectiel-schade = dmg * ' + (C.proj_dmg[1] || C.proj_dmg[0]), new RegExp('dmg: m\\.dmg \\* ' + esc(C.proj_dmg[1] || C.proj_dmg[0]) + ','), 'dmg*' + C.proj_dmg[1]],
  ['projectiel treft binnen ' + C.proj_hitStraal + ' px', new RegExp('Math\\.abs\\(p\\.x - o\\.x\\) < ' + C.proj_hitStraal), '< ' + C.proj_hitStraal],
  ['treffer-meter ' + C.meter_gain_doel + '\u00d7 voor het doel', new RegExp('o\\.meter \\+ p\\.dmg \\* ' + esc(C.meter_gain_doel)), C.meter_gain_doel],
  ['fonkel op ' + C.spark_y, new RegExp('y: ' + esc(C.spark_y) + ', t: 0, big'), C.spark_y],
  ['schok bij super = ' + C.super_shake, new RegExp('m\\.superflag \\? ' + C.super_shake), C.super_shake],
  ['flits bij super = ' + C.super_flash, new RegExp('flash = ' + C.super_flash), C.super_flash],
  ['ontlading ' + C.flash_treffer + ' ms bij treffer', new RegExp('o\\.flash = ' + C.flash_treffer + ';'), C.flash_treffer],
  ['aanvaller-verplaatsing spreidt over de stap (dt / dur)', /m\.adv \* as \* \(dt \/ T\)/, 'dt/dur'],
];
for (const [naam, rx, verw] of codes) {
  if (rx.test(js)) { ok++; console.log(' ✓ ' + naam); }
  else { fout++; console.log(' ✗ ' + naam + ' — niet gevonden (originieel: ' + verw + ')'); }
}
kont += codes.length;

const afgeleid = Object.entries(MOVES).filter(([, m]) => m.bron && m.bron !== 'c6c2056').map(([k]) => k);
console.log('\noriginiele moves afgedwongen : ' + kont + ' controles, ' + ok + ' OK, ' + fout + ' fout');
console.log('moves ZONDER originaal getal : ' + afgeleid.length + ' → ' + afgeleid.join(', '));
console.log('   (die houden hun eigen timing-familie en staan in MOVES op bron:\'afgeleid …\')');
process.exitCode = fout ? 1 : 0;
