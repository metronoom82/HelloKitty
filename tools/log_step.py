#!/usr/bin/env python3
"""log_step.py — houdt het proces live volgbaar in één commando.

Doet twee dingen:
  1. voegt een log-regel toe aan inventory/worklog.json (nieuwste onderin,
     status.json toont de laatste 30)
  2. regenereert gallery/status.json (wat gallery/index.html pollt)

Opties:
  --active <id>   markeer deze stap als 'active' (nu bezig), rest ongewijzigd
  --done <id>     markeer deze stap als 'done' (alleen met bewijs in de log!)
  --evidence <t>  vervang de evidence-tekst van de (--active/--done)-stap

Voorbeelden:
  python3 tools/log_step.py "bliksem-render98.8% + oogcheck ok"
  python3 tools/log_step.py --active tilesrc "DMA-trace $420B gestart"
  python3 tools/log_step.py --done title4 "99.6% + check-PNG, commit 552b816"
"""
import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKLOG = ROOT / "inventory" / "worklog.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("msg", nargs="?", default="", help="log-regel (nieuwste onderin)")
    ap.add_argument("--active", metavar="ID", help="zet stap op active")
    ap.add_argument("--done", metavar="ID", help="zet stap op done")
    ap.add_argument("--evidence", default=None, help="evidence van --active/--done-stap")
    a = ap.parse_args()

    d = json.loads(WORKLOG.read_text())
    steps = d.setdefault("steps", [])

    if a.done:
        hit = False
        for s in steps:
            if s["id"] == a.done:
                s["state"] = "done"
                if a.evidence:
                    s["evidence"] = a.evidence
                hit = True
        if not hit:
            sys.exit(f"onbekende stap-id: {a.done}")

    if a.active:
        # hooguit één active
        for s in steps:
            if s["state"] == "active" and s["id"] != a.active:
                s["state"] = "done" if (a.evidence or s["evidence"]) else "todo"
        hit = False
        for s in steps:
            if s["id"] == a.active:
                s["state"] = "active"
                if a.evidence:
                    s["evidence"] = a.evidence
                hit = True
        if not hit:
            sys.exit(f"onbekende stap-id: {a.active}")

    if a.msg:
        d.setdefault("log", []).append({
            "ts": datetime.datetime.utcnow().strftime("%Y-%m-%d"),
            "msg": a.msg,
        })

    d["updated"] = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    WORKLOG.write_text(json.dumps(d, indent=1, ensure_ascii=False))

    subprocess.run([sys.executable, str(ROOT / "tools" / "live_status.py")], check=True)
    states = {s["id"]: s["state"] for s in d["steps"]}
    counts = {"done": 0, "active": 0, "todo": 0}
    for st in states.values():
        counts[st] = counts.get(st, 0) + 1
    print(f"status.json: {counts}")
    if a.msg:
        print(f"log: {a.msg}")


if __name__ == "__main__":
    main()
