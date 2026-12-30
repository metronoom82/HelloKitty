#!/usr/bin/env python3
"""live_status.py — bouwt gallery/status.json uit ECHTE bronnen.

  * inventory/worklog.json  -> stappen (done/active/todo), eerlijk bijgehouden
  * filesystem-scan         -> artefacten: bestaat + mtime + bytes (geen schatting)
  * poort 8000              -> socket-check + pid van http.server

Roepling: python3 tools/live_status.py
De galerij-HTML pollt status.json elke paar seconden.
"""
import json
import os
import socket
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "gallery"
WORKLOG = ROOT / "inventory" / "worklog.json"
OUT = GALLERY / "status.json"
POORTEN = [int(x) for x in (os.environ.get("PREVIEW_PORTS") or "8080,8000").split(",")]

# Artefacten die live gevolgd worden (pad relatief aan repo-root)
ARTIFACT_GLOBS = [
    "extracted/assets/composed/*.png",
    "extracted/assets/sprites/*.png",
    "extracted/assets/static_hud/*.png",
    "extracted/assets/tilesets/blob-03*.png",
    "extracted/assets/tilemaps/blob-03*.png",
]
# Max items per groep in status.json (houdt het bestand klein)
GROUP_LIMIT = 400


def check_server():
    info = {"port": None, "ok": False, "pid": None, "url_path": "/gallery/"}
    # De demo draait op 8080 (tools/serve_battle.py); 8000 was de oudere http.server.
    # Eerste poort die antwoordt wint, anders meldt de galerij "server offline" terwijl
    # de preview gewoon leeft.
    for poort in POORTEN:
        try:
            with socket.create_connection(("127.0.0.1", poort), timeout=1.0):
                info["port"], info["ok"] = poort, True
                break
        except OSError:
            continue
    if not info["ok"]:
        return info
    for patroon in ("serve_battle.py", "http.server %d" % info["port"]):
        try:
            out = subprocess.check_output(["pgrep", "-f", patroon], text=True, timeout=3).split()
            if out:
                info["pid"] = int(out[0])
                break
        except (subprocess.SubprocessError, OSError, ValueError):
            pass
    return info


def scan_artifacts():
    groups = {}
    for pattern in ARTIFACT_GLOBS:
        key = pattern.split("/")[-2]  # bv. "composed", "sprites"
        entries = []
        for p in sorted(ROOT.glob(pattern))[:GROUP_LIMIT]:
            st = p.stat()
            entries.append({
                "path": str(p.relative_to(ROOT)),
                "mtime": int(st.st_mtime),
                "bytes": st.st_size,
            })
        groups[key] = {"count": len(list(ROOT.glob(pattern))), "files": entries}
    return groups


def main():
    try:
        worklog = json.loads(WORKLOG.read_text())
    except (OSError, json.JSONDecodeError) as e:
        worklog = {"steps": [], "log": [], "note": f"worklog onleesbaar: {e}"}

    steps = worklog.get("steps", [])
    counts = {"done": 0, "active": 0, "todo": 0}
    for s in steps:
        counts[s.get("state", "todo")] = counts.get(s.get("state", "todo"), 0) + 1

    status = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "server": check_server(),
        "steps": steps,
        "counts": counts,
        "artifacts": scan_artifacts(),
        "log": worklog.get("log", [])[-30:],
        "note": worklog.get("note", ""),
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1))
    tmp.replace(OUT)  # atomisch -> geen half JSON in de browser
    print(f"status.json: {counts} server_ok={status['server']['ok']}")


if __name__ == "__main__":
    main()
