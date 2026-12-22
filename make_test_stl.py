"""Synthetic HueForge-like relief for testing cut_puzzle.py.

z(x, y) = BASE + (TOP - BASE) * (x + y) / (2 * SIZE): a diagonal gradient from the base
thickness to the full height, meshed on a 0.4 mm grid like a HueForge export, closed with
side walls and a flat bottom at z = 0. Also writes a HueForge-style _describe.txt.
"""
import sys
from pathlib import Path

import use_venv  # noqa: F401  (restarts under .venv/bin/python if needed)

import numpy as np
import trimesh

SIZE, BASE, TOP, PITCH = 100.0, 0.48, 2.0, 0.4


def height(x, y):
    return BASE + (TOP - BASE) * (x + y) / (2 * SIZE)


def main(out: Path):
    n = int(round(SIZE / PITCH)) + 1
    xs = np.linspace(0, SIZE, n)
    X, Y = np.meshgrid(xs, xs, indexing="xy")
    top = np.column_stack([X.ravel(), Y.ravel(), height(X, Y).ravel()])
    bot = top.copy()
    bot[:, 2] = 0.0
    V = np.vstack([top, bot])
    idx = np.arange(n * n).reshape(n, n)  # idx[row=y, col=x]
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    tq = np.vstack([np.column_stack([a.ravel(), b.ravel(), d.ravel()]),
                    np.column_stack([a.ravel(), d.ravel(), c.ravel()])])
    F = [tq, tq[:, ::-1] + n * n]
    # perimeter, counter-clockwise seen from above
    ring = np.concatenate([idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]])
    p, q = ring, np.roll(ring, -1)
    F += [np.column_stack([p, p + n * n, q]), np.column_stack([q, p + n * n, q + n * n])]
    m = trimesh.Trimesh(V, np.vstack(F), process=True)
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0, "bad test mesh"
    m.export(out)
    exp = SIZE * SIZE * (BASE + TOP) / 2
    print(f"{out}: {len(m.faces)} tris, volume {m.volume:.2f} (expected {exp:.2f}), bounds {m.bounds.tolist()}")
    Path(str(out)[:-4] + "_describe.txt").write_text(
        "Project: gradient-test.hfp\n\n"
        "Print at 100% infill with a layer height of 0.08mm with a base layer of 0.16mm\n\n"
        f" The Model is {SIZE:g}x{SIZE:g}mm in size\n\n"
        f" You may print at higher layer heights below the Base Thickness of {BASE}mm\n"
        f" The Max allowed Thickness is {TOP}mm and the Actual Thickness is {TOP}mm\n\n"
        "Swap Instructions:\n\tStart with Black\n\tAt layer #8 (0.72mm) swap to Grey\n"
        "\tAt layer #14 (1.20mm) swap to White for the rest.\n")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "test/gradient.stl"))
