#!/usr/bin/env python3
"""README figures from explainer/geom.json (pure geometry, no photo data).

    .venv/bin/python docs/make_figures.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
G = json.loads((HERE.parent / "explainer" / "geom.json").read_text())
EDGE, INNER, LINE = "#e8a33d", "#7aa6c2", "#1f2a33"


def svg(paths, view, w):
    x, y, vw, vh = view
    h = round(w * vh / vw)
    body = "\n".join(paths)  # geom.json is already in SVG orientation (y down), as the explainer draws it
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x} {y} {vw} {vh}">'
            f'<rect x="{x}" y="{y}" width="{vw}" height="{vh}" fill="#ffffff"/>{body}</svg>\n')


def piece(d, fill):
    return f'<path d="{d}" fill="{fill}" stroke="{LINE}" stroke-width="0.6" stroke-linejoin="round"/>'


# 1. the 200 mm square puzzle: interior pieces blue, edge pieces amber
pieces = [piece(p["d"], EDGE if p["e"] else INNER) for p in G["pieces"]]
(HERE / "tiling.svg").write_text(svg(pieces, (-104, -104, 208, 208), 480))

# 2. the box from above: body, lid recess, wells
b = G["box"]
box = [f'<path d="{b["outer"]}" fill="#f4f1ea" stroke="{LINE}" stroke-width="0.8"/>',
       f'<path d="{b["recess"]}" fill="none" stroke="{LINE}" stroke-width="0.4" stroke-dasharray="3 2"/>']
box += [f'<path d="{w["d"]}" fill="{INNER if w["k"] == "tile" else EDGE}" fill-opacity="0.55" '
        f'stroke="{LINE}" stroke-width="0.5"/>' for w in b["wells"]]
(HERE / "box.svg").write_text(svg(box, (-108, -108, 216, 216), 480))

# 3. other outlines, side by side, captioned
LABEL = {"round": "Round, medium", "hexagon": "Hexagon, small", "heart": "Heart, large", "oval": "Oval, medium"}
names = list(G["thumbs"])
row = []
for i, name in enumerate(names):
    dx = i * 220
    row.append(f'<g transform="translate({dx},0)">' +
               "".join(piece(p["d"], EDGE if p.get("e") else INNER) for p in G["thumbs"][name]["pieces"]) +
               f'<text x="0" y="124" font-family="Helvetica, Arial, sans-serif" font-size="13" text-anchor="middle" '
               f'fill="{LINE}">{LABEL.get(name, name)}: {G["thumbs"][name]["n"]} pieces</text></g>')
(HERE / "shapes.svg").write_text(svg(row, (-105, -105, 220 * len(names) - 10, 240), 880))
print("wrote", *(p.name for p in sorted(HERE.glob("*.svg"))))
