#!/usr/bin/env python3
"""moves_uit_origineel.py — bouwt de MOVES-tabel in battle.html uit inventory/origineel.json.

Waarom een script en niet met de hand overschrijven: "hetzelfde als het origineel"
moet aantoonbaar uit het origineel volgen. Dit schrijft de tabel die gegenereerd is,
zodat tools/moves_controleer.js hem afterwards kan afdwingen against de source data.

Regels die hieruit volgen (elke getal komt uit git c6c2056):
  dur            = originele stap-duur
  start          = round(contact * dur)          -> het hitboxmoment van het origineel
  active         = clamp(round((dur-start)*0.45), 90, 200)
  rec            = dur - start - active          -> start+active+rec = dur, exact
  dmg            = origineel
  gain           = dmg * 1.1                     -> de meterformule van de oude step()
  adv / kbv      = verplaatsing in px langs de as aanvaller->doel, uit move:[adx,bdx]
  fx             = originele fx-naam (spark/arcs/star/heart/ringV)
  react          = animering van de verdediger in het origineel (guard/hurt/hurt2/dizzy)
  label          = originele caption, gesplitst op '→' (deel 1 = move, deel 2 = blok-uitkomst)
Moves die het origineel NIET scriptte (sidekick/sweep/lariat/heavy/orbcast/special*)
krijgen de timing-familie van hun naaste originele verwant en staan gemarkeerd met
bron:'afgeleid' — dat is géén origineel getal en wordt ook niet als zodanig verkocht.
"""
import json, re, sys, os

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
orig = json.load(open(os.path.join(W, "inventory", "origineel.json")))
OM = orig["moves"]

# engine-eigen velden die het origineel niet kende (bereik/chip/stun/cost/knoppen):
# die blijven staan zoals ze zijn — hier alleen de originiele waarden overheen.
HAND = {
    "jab":      dict(reach=88,  chip=1, stun=170),
    "cross":    dict(reach=94,  chip=1, stun=220),
    "chain":    dict(reach=98,  chip=2, stun=270),
    "highkick": dict(reach=106, chip=2, stun=240, overhead=True),
    "spinkick": dict(reach=110, chip=2, stun=260),
    "sidekick": dict(reach=102, chip=2, stun=240),
    "sweep":    dict(reach=114, chip=2, stun=320, low=True),
    "lariat":   dict(reach=116, chip=2, stun=270),
    "heavy":    dict(reach=106, chip=3, stun=290),
    "rush":     dict(reach=102, chip=2, stun=280),
    "grapple":  dict(reach=74,  chip=0, stun=430, throw=True),
    "air":      dict(reach=104, chip=2, stun=250, aerial=True),
    "super":    dict(reach=136, chip=6, stun=640, cost=50, superflag=True),
    "piethrow": dict(proj=True), "pagethrow": dict(proj=True), "orbcast": dict(proj=True),
    "special":  dict(proj=True), "special2": dict(proj=True), "special3": dict(proj=True),
}
NAAM = {
    "jab": "jab", "cross": "kruisklap", "chain": "keten (4 fase)", "highkick": "hoge trap",
    "spinkick": "spintrap", "sidekick": "zijtrap", "sweep": "veegtrap", "lariat": "lariat",
    "heavy": "zware slag", "rush": "klauwrush", "grapple": "grapple", "air": "luchtschop",
    "piethrow": "taartworp", "pagethrow": "paginawerp", "orbcast": "orbworp",
    "special": "speciaal", "special2": "speciaal twee", "special3": "speciaal drie",
    "super": "\u2605 SUPER \u2605",
}
# families voor de moves zonder originaal voorbeeld: timing/px/fx van de naaste verwant
AFGELEID = {
    "sidekick": ("highkick", 8, "spark"),
    "sweep":    ("highkick", 7, "arcs"),
    "lariat":   ("chain",    9, "arcs"),
    "heavy":    ("chain",   11, "star"),
    "orbcast":  ("pagethrow", 9, None),
    "special":  ("piethrow", 9, None),
    "special2": ("piethrow", 9, None),
    "special3": ("piethrow", 10, None),
}

def as_pairs(key, team):
    """originele move:[adx,bdx] -> (adv, kbv) langs de as aanvaller->doel.
    Team a viel vanuit links aan (as = rechts), team b vanuit rechts (as = links),
    dus teken-bewerkingen van team b draaien om."""
    mv = OM[key]["per_team"][team].get("move")
    if not mv:
        return 0, 0
    if team == "a":
        return mv[0], mv[1] * -1        # aanvaller naar doel, verdediger langs dezelfde as
    return mv[1] * -1, mv[0] * -1       # gespiegeld: B valt aan naar links toe

def calc(dur, contact, proj=False):
    start = round(contact * dur)
    if proj:                       # projectiel: het contactmoment IS de afgifte
        return start, 0, dur - start
    active = max(90, min(200, round((dur - start) * 0.45)))
    return start, active, dur - start - active   # som = dur, exact

rijen, gemarkeerd = [], []
for key in HAND:
    ofam = key if key in OM else AFGELEID[key][0]
    _pt = OM[ofam]["per_team"]
    o = _pt["a"] if "a" in _pt else next(iter(_pt.values()))
    afgeleid = key not in OM
    dmg = AFGELEID[key][1] if afgeleid else OM[key]["dmg"]
    start, active, rec = calc(o["dur"], o["contact"], bool(HAND[key].get("proj")))

    pt = OM[ofam]["per_team"]
    team = "a" if "a" in pt else next(iter(pt))
    adv, kbv = (0, 0) if pt[team].get("move") is None else as_pairs(ofam, team)
    fx = (AFGELEID[key][2] if afgeleid and AFGELEID[key][2] else pt[team].get("fx")) or None
    react = pt[team]["defensie"]
    lbl = pt[team].get("label") or ""
    basis, _, blokdeel = lbl.partition("\u2192")
    blokdeel = blokdeel.strip()
    if blokdeel and blokdeel.lower() not in ("block", "guard", "dekt"):
        basis, blokdeel = lbl.strip(), ""          # 'lift \u2192 throw' hoort bij de move zelf
    v = dict(naam=NAAM[key], start=start, active=active if not OM[ofam]["per_team"][team].get("proj") else None,
             rec=rec, dmg=dmg, gain=round(dmg * 1.1, 1), adv=adv, kbv=kbv, fx=fx, react=react,
             label=basis.strip(), label_blok=blokdeel)
    v.update({k: x for k, x in HAND[key].items()})
    if afgeleid:
        v["label"] = NAAM[key]                     # familie-caption opschrijven zou liegen
        v["label_blok"] = "" if ofam == "highkick" else v["label_blok"]
        v["bron"] = "afgeleid van " + ofam
        gemarkeerd.append(key)
    else:
        v["bron"] = "c6c2056"
    # per-team correcties: origineel scriptte air/highkick enz. maar voor \u00e9\u00e9n team
    if key in OM and len(OM[key]["per_team"]) == 2:
        a, b = OM[key]["per_team"]["a"], OM[key]["per_team"]["b"]
        v["team"] = {"a": {"fx": a.get("fx"), "adv": as_pairs(key, "a")[0], "kbv": as_pairs(key, "a")[1], "react": a["defensie"]},
                     "b": {"fx": b.get("fx"), "adv": as_pairs(key, "b")[0], "kbv": as_pairs(key, "b")[1], "react": b["defensie"]}}
    rijen.append((key, v))

def fmt(k, v):
    del v["label_blok"]
    del v["label"]
    return None

# tekst bouwen (sleutelvolgorde vast, zodat de diff stabiel is)
lines = ["const MOVES = {"]
for k, v in rijen:
    d = dict(naam="'%s'" % v["naam"], start=v["start"], active=v["active"] or 0, rec=v["rec"])
    if v.get("reach"): d["reach"] = v["reach"]
    if "chip" in v: d["chip"] = v["chip"]
    d["dmg"] = v["dmg"]
    if "stun" in v: d["stun"] = v["stun"]
    d["gain"] = v["gain"]
    if "cost" in v: d["cost"] = v["cost"]
    if v["adv"]: d["adv"] = v["adv"]
    if v["kbv"]: d["kbv"] = v["kbv"]
    if v["fx"]: d["fx"] = "'%s'" % v["fx"]
    if v["react"]: d["react"] = "'%s'" % v["react"]
    if v.get("proj"): d["proj"] = 1
    for b in ("throw", "overhead", "low", "aerial", "superflag"):
        if v.get(b): d[b] = 'true'
    d["label"] = "'%s'" % v["label"]
    if v.get("label_blok"): d["labelblok"] = "'%s'" % v["label_blok"]
    d["bron"] = "'%s'" % v["bron"]
    if "team" in v:
        d["teamA"] = "{fx:'%s',adv:%d,kbv:%d,react:'%s'}" % (v["team"]["a"]["fx"] or "", v["team"]["a"]["adv"], v["team"]["a"]["kbv"], v["team"]["a"]["react"])
        d["teamB"] = "{fx:'%s',adv:%d,kbv:%d,react:'%s'}" % (v["team"]["b"]["fx"] or "", v["team"]["b"]["adv"], v["team"]["b"]["kbv"], v["team"]["b"]["react"])
    body = ", ".join("%s:%s" % (kk, vv) for kk, vv in d.items())
    lines.append("  %s: {%s}," % (k + " " * max(0, 10 - len(k)), body))
lines.append("};")
nieuw = "\n".join(lines)

if "--schrijf" in sys.argv:
    p = os.path.join(W, "battle.html")
    s = open(p, encoding="utf-8").read()
    i = s.index("const MOVES = {")
    j = s.index("\n};", i) + 3
    s = s[:i] + nieuw + s[j:]
    open(p, "w", encoding="utf-8").write(s)
    print("MOVES-tabel herschreven uit origineel:", len(rijen), "moves")
else:
    print(nieuw)
print("gemarkeerd als afgeleid (geen originaal getal):", ", ".join(gemarkeerd))
