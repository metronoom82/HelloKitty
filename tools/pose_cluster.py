#!/usr/bin/env python3
"""pose_cluster.py — groepeert fighter-frames op unieke pose.

Per frame: alpha-kaart (8x8 bezette-cells) + afmetingen + parts.
Frames met identieke/signature-achtige alpha-kaart = zelfde pose (animatie-frames).

CLI:
  scan [bank]        cluster een bank (default $88), toon clusters
  sheet <bank>       bouw contact-sheet van1 referentie per cluster (visueel labellen)
  labels <bank>      toon cluster-lijst met referentie-frame-paden (voor labeling)
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = os.path.join(ROOT, "inventory/asset_catalog.csv")
SPRITES = os.path.join(ROOT, "extracted/assets/sprites")


def load_frames(bank="$88"):
    rows = list(csv.DictReader(open(CAT)))
    return [r for r in rows if r["bank"] == bank
            and r["category"] == "fighter_candidate_groot"]


def alpha_sig(path, grid=8):
    """Alpha-kaart als string: # = bezet, . = leeg, in grid x grid cells."""
    try:
        w, h, rgba = read_png(path)
    except Exception:
        return None
    # crop naar content-bbox
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if rgba[(y * w + x) * 4 + 3] > 16:
                minx = min(minx, x); maxx = max(maxx, x)
                miny = min(miny, y); maxy = max(maxy, y)
    if maxx < 0:
        return None
    bw, bh = maxx - minx + 1, maxy - miny + 1
    sig = []
    for gy in range(grid):
        row = ""
        for gx in range(grid):
            # cel = bbox-deel
            x0 = minx + gx * bw // grid
            x1 = minx + (gx + 1) * bw // grid
            y0 = miny + gy * bh // grid
            y1 = miny + (gy + 1) * bh // grid
            cnt = tot = 0
            for y in range(y0, max(y0 + 1, y1)):
                for x in range(x0, max(x0 + 1, x1)):
                    tot += 1
                    if rgba[(y * w + x) * 4 + 3] > 16:
                        cnt += 1
            row += "#" if tot and cnt * 2 > tot else "."
        sig.append(row)
    return "|".join(sig)


def hamming(a, b):
    return sum(1 for ca, cb in zip(a, b) if ca != cb)


def cluster(bank="$88", grid=8, max_dist=6):
    frames = load_frames(bank)
    print("loading %d frames..." % len(frames))
    sigs = []
    for r in frames:
        p = os.path.join(SPRITES, r["file"].split("/")[-1])
        # file-pad in catalogus is al een pad; pak basename
        p = os.path.join(SPRITES, os.path.basename(r["file"]))
        s = alpha_sig(p, grid)
        if s:
            sigs.append((r, s))
    print("got %d signatures" % len(sigs))

    # greedy clustering
    clusters = []  # list of (sig, [frames])
    for r, s in sigs:
        placed = False
        for i, (csig, members) in enumerate(clusters):
            if hamming(s.replace("|", ""), csig.replace("|", "")) <= max_dist:
                members.append(r)
                placed = True
                break
        if not placed:
            clusters.append((s, [r]))

    clusters.sort(key=lambda c: -len(c[1]))
    return clusters


def cmd_scan(bank="$88"):
    clusters = cluster(bank)
    print()
    print("=== %s: %d unieke poses (van %d frames) ===" % (
        bank, len(clusters), sum(len(m) for _, m in clusters)))
    print()
    for i, (sig, members) in enumerate(clusters):
        w, h = members[0]["width"], members[0]["height"]
        print("pose %02d: %2d frames  %sx%s  e.g. %s" % (
            i, len(members), w, h, members[0]["asset_id"]))
        for row in sig.split("|"):
            print("        " + row)
    return clusters


def cmd_sheet(bank="$88"):
    """Bouw1 contact-sheet met1 referentie-frame per cluster."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from sheet_build import canvas, blit, draw_text, write_png
    clusters = cluster(bank)
    os.makedirs(os.path.join(ROOT, "extracted/assets/battle/pose_clusters"), exist_ok=True)

    # laad1 referentie per cluster
    refs = []
    for i, (sig, members) in enumerate(clusters):
        r = members[0]
        p = os.path.join(SPRITES, os.path.basename(r["file"]))
        try:
            w, h, rgba = read_png(p)
            refs.append((i, r["asset_id"], w, h, bytearray(rgba)))
        except Exception:
            pass

    if not refs:
        print("geen refs")
        return

    pad = 6
    label_h = 14
    cols = 8
    cell_w = max(r[2] for r in refs) + pad * 2
    cell_h = max(r[3] for r in refs) + pad * 2 + label_h
    rows = (len(refs) + cols - 1) // cols
    W, H = cols * cell_w, rows * cell_h + 20
    dst, dw, dh = canvas(W, H, rgba=(0, 0, 0, 255))
    draw_text(dst, dw, dh, "pose clusters - %s" % bank, 8, 6, color=(255, 107, 157))

    for n, (idx, aid, sw, sh, srgba) in enumerate(refs):
        col, row = n % cols, n // cols
        x = col * cell_w + (cell_w - sw) // 2
        y = 20 + row * cell_h + pad
        blit(dst, dw, dh, srgba, sw, sh, x, y)
        label = "%02d" % idx
        lx = col * cell_w + (cell_w - len(label) * 12) // 2
        draw_text(dst, dw, dh, label, lx, y + sh + 2, color=(255, 255, 0))

    out = os.path.join(ROOT, "extracted/assets/battle/pose_clusters",
                       "clusters_%s.png" % bank.replace("$", ""))
    write_png(out, dw, dh, bytes(dst))
    print("sheet: %s (%dx%d, %d clusters)" % (out, dw, dh, len(refs)))


def cmd_labels(bank="$88"):
    clusters = cluster(bank)
    os.makedirs(os.path.join(ROOT, "extracted/assets/battle/pose_clusters"), exist_ok=True)
    out = os.path.join(ROOT, "extracted/assets/battle/pose_clusters",
                       "labels_%s.txt" % bank.replace("$", ""))
    with open(out, "w") as f:
        for i, (sig, members) in enumerate(clusters):
            r = members[0]
            f.write("pose %02d | %d frames | %sx%s | %s | ref=%s\n" % (
                i, len(members), r["width"], r["height"], r["asset_id"],
                os.path.basename(r["file"])))
    print("labels: %s (%d poses)" % (out, len(clusters)))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    bank = sys.argv[2] if len(sys.argv) > 2 else "$88"
    cmd = sys.argv[1]
    if cmd == "scan":
        cmd_scan(bank)
    elif cmd == "sheet":
        cmd_sheet(bank)
    elif cmd == "labels":
        cmd_labels(bank)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
