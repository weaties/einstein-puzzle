#!/usr/bin/env python3
"""Turn a cut_puzzle.py 3MF into a Bambu Studio project with the HueForge print settings baked in:
layer height, first layer, 100% infill, one filament per colour (AMS) and the filament changes
at the HueForge swap heights. Then slice it headless and check the changes landed where they should.

    .venv/bin/python make_print_job.py photo/puzzle-spectre --centre 4 --name test-4
    .venv/bin/python make_print_job.py photo/puzzle-spectre                    # the whole puzzle

Writes <dir>/<name>.bambu.3mf (open and edit in Bambu Studio) and <name>.<printer>.gcode.3mf
(sliced, ready to send). Printer, presets and the CLI plumbing come from the maker hub's
tools/bambu/slice.py.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import use_venv  # noqa: F401  (restarts under .venv/bin/python if needed)

import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cut_puzzle import read_swaps, write_3mf  # noqa: E402

HUB_SLICE = Path.home() / "src/solidcraft/tools/bambu/slice.py"
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("hub_slice", HUB_SLICE)
bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bs)

COLOURS = {"black": "#000000", "grey": "#8E9089", "gray": "#8E9089", "white": "#FFFFFF",
           "blue gray": "#5B6579", "blue grey": "#5B6579"}


def colour_of(name: str) -> str:
    n = name.lower()
    for k, v in COLOURS.items():
        if k in n:
            return v
    return "#808080"


def custom_gcode_xml(swaps, plate=1):
    """Bambu's per-layer filament changes (type 2 = tool change, applied before the layer at top_z)."""
    rows = "".join(f'<layer top_z="{h:.2f}" type="2" extruder="{k}" color="{c}" extra="" gcode="tool_change"/>\n'
                   for h, k, c in swaps)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n<plate>\n'
            f'<plate_info id="{plate}"/>\n{rows}<mode value="MultiAsSingle"/>\n</plate>\n</custom_gcodes_per_layer>\n')


def run_cli(args, cwd):
    r = subprocess.run([str(bs.EXE), "--debug", "1", *args], capture_output=True, text=True, cwd=cwd)
    res = json.load(open(Path(cwd) / "result.json")) if (Path(cwd) / "result.json").exists() else {}
    if r.returncode != 0 or res.get("return_code", 0) != 0:
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-10:])
        sys.exit(f"Bambu Studio failed: {res.get('error_string', '')}\n{tail}")
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("puzzle_dir", type=Path, help="cut_puzzle.py output folder (puzzle.3mf + pieces.json)")
    ap.add_argument("--centre", type=int, help="only the N pieces nearest the middle (a test print)")
    ap.add_argument("--pieces", help="only these piece numbers, e.g. 60,61,70,71")
    ap.add_argument("--name", default="puzzle")
    ap.add_argument("--printer", help="default: the printer selected in Bambu Studio")
    a = ap.parse_args()

    d = a.puzzle_dir
    meta = json.load(open(d / "pieces.json"))
    src_stl = Path(meta["source"])
    if not src_stl.is_absolute():
        src_stl = (HERE / src_stl)
    swap_file, swaps, info = read_swaps(src_stl, None)
    if not swaps:
        sys.exit(f"no swap instructions found next to {src_stl}")
    layer, first = info.get("layer", 0.08), info.get("first_layer", 0.16)

    # filaments in order of use: start colour, then each swap
    names = [info.get("start", "Black")] + [w for _, _, w in swaps]
    cols = [colour_of(n) for n in names]

    # which pieces
    rows = meta["pieces"]
    if a.pieces:
        keep = [int(x) for x in a.pieces.split(",")]
    elif a.centre:
        c = np.mean([r["centroid"] for r in rows], axis=0)
        keep = [r["n"] for r in sorted(rows, key=lambda r: math.dist(r["centroid"], c))[:a.centre]]
    else:
        keep = [r["n"] for r in rows]
    keep = sorted(keep)

    sc = trimesh.load(d / "puzzle.3mf", force="scene")
    meshes = {}
    for node in sc.graph.nodes_geometry:
        T, g = sc.graph[node]
        m = sc.geometry[g].copy()
        m.apply_transform(T)
        meshes[g] = m
    objs = [(f"piece {n}", meshes[f"piece {n}"]) for n in keep]
    # centre the selection on the plate, Z untouched
    lo = np.min([m.bounds[0] for _, m in objs], axis=0)
    hi = np.max([m.bounds[1] for _, m in objs], axis=0)
    shift = (128 - (lo[0] + hi[0]) / 2, 128 - (lo[1] + hi[1]) / 2, 0)
    for _, m in objs:
        m.apply_translation(shift)
    if abs(lo[2]) > 1e-3:
        sys.exit(f"lowest point is z={lo[2]}, expected 0")

    # presets: printer from Bambu Studio, process nearest the layer height, PLA Basic per colour
    idx = bs.index_presets()
    printer, why = bs.pick_printer(a.printer)
    machine = bs.flatten(idx, printer)
    tag = printer.removeprefix("Bambu Lab ").replace(" 0.4 nozzle", "")
    fine = [n for n in bs.compatible(idx, "process", printer) if n.startswith(f"{layer:.2f}mm ")]
    process_name = sorted(fine, key=len)[0] if fine else bs.pick_process(idx, printer, layer)
    process = bs.flatten(idx, process_name)
    fil_name = bs.pick_filament(idx, "PLA", printer)
    settings = {"layer_height": f"{layer:g}", "initial_layer_print_height": f"{first:g}",
                "sparse_infill_density": "100%", "sparse_infill_pattern": "zig-zag"}
    for k, v in settings.items():
        if k not in process:
            sys.exit(f"process preset has no {k}")
        process[k] = v
    process["curr_bed_type"] = idx.get(machine["printer_model"], {}).get("default_bed_type") or "Textured PEI Plate"

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        plain = tmp / "plain.3mf"
        write_3mf(plain, objs)
        json.dump(machine, open(tmp / "machine.json", "w"))
        json.dump(process, open(tmp / "process.json", "w"))
        fpaths = []
        for i, (n, c) in enumerate(zip(names, cols), 1):
            f = bs.flatten(idx, fil_name)
            f["filament_colour"] = [c]
            f["filament_settings_id"] = [fil_name]
            p = tmp / f"filament{i}.json"
            json.dump(f, open(p, "w"))
            fpaths.append(str(p))
        common = ["--load-settings", f"{tmp / 'machine.json'};{tmp / 'process.json'}",
                  "--load-filaments", ";".join(fpaths)]

        # Bambu Studio's CLI cannot re-slice a project it exported unsliced ("No valid nozzle"),
        # so: 1. slice the plain 3MF with the presets, 2. turn that sliced project into the
        # deliverable (G-code dropped, settings fixed, filament changes added), 3. slice it again.
        w1 = tmp / "w1"; w1.mkdir()
        run_cli(["--outputdir", str(w1), "--slice", "0", "--arrange", "0", "--orient", "0",
                 "--export-3mf", "first.gcode.3mf", *common, str(plain)], w1)
        changes = [(h, k, cols[k - 1]) for k, (_, h, _) in enumerate(swaps, 2)]
        final = d / f"{a.name}.bambu.3mf"
        nf = len(names)
        with zipfile.ZipFile(w1 / "first.gcode.3mf") as zi, zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as zo:
            for item in zi.infolist():
                fn = item.filename
                if fn == "Metadata/custom_gcode_per_layer.xml" or fn.endswith((".gcode", ".gcode.md5", ".md5")):
                    continue
                data = zi.read(fn)
                if fn == "Metadata/project_settings.config":
                    cfg = json.loads(data)
                    # each layer is one colour, so no prime tower (its default spot is outside the
                    # second nozzle's reach on the X2D); every filament on nozzle 1 via the AMS
                    cfg["enable_prime_tower"] = "0"
                    cfg["filament_map_mode"] = "Manual"
                    cfg["filament_map"] = ["1"] * nf
                    if "filament_nozzle_map" in cfg:
                        cfg["filament_nozzle_map"] = [cfg["filament_nozzle_map"][0]] * nf
                    data = json.dumps(cfg, indent=4)
                zo.writestr(item, data)
            zo.writestr("Metadata/custom_gcode_per_layer.xml", custom_gcode_xml(changes))
        w2 = tmp / "w2"; w2.mkdir()
        run_cli(["--outputdir", str(w2), "--slice", "0", "--export-3mf", "out.gcode.3mf", str(final.resolve())], w2)
        gout = d / f"{a.name}.{bs.short(printer)}.gcode.3mf"
        (w2 / "out.gcode.3mf").replace(gout)

    # verify from the G-code
    with zipfile.ZipFile(gout) as z:
        g = z.read("Metadata/plate_1.gcode").decode(errors="replace")
        cfg = z.read("Metadata/project_settings.config").decode(errors="replace") \
            if "Metadata/project_settings.config" in z.namelist() else ""
    s = bs.summarise(gout)
    z_now, first_z, layer_z, changes_found = None, None, [], []
    for line in g.splitlines():
        if line.startswith("; Z_HEIGHT:") or line.startswith(";Z:"):
            z_now = float(line.split(":")[1])
            layer_z.append(z_now)
        m = re.match(r"^\s*T(\d+)\b", line)
        if m and layer_z and int(m.group(1)) < 16:  # T65279/T65535 = unload at the end
            t = int(m.group(1))
            if (changes_found[-1][1] if changes_found else 0) != t:
                changes_found.append((layer_z[-1], t))
    lz = sorted(set(layer_z))
    print(f"printer   {printer} ({why})\nprocess   {process_name} + {settings}")
    print(f"filaments " + ", ".join(f"{k}: {n} {c}" for k, (n, c) in enumerate(zip(names, cols), 1)))
    print(f"pieces    {keep}")
    grams = re.search(r"total filament weight \[g\] : ([\d.,]+)", g)
    per = [float(x) for x in grams.group(1).split(",")] if grams else []
    print(f"\n{final}\n{gout}\n  {s['time']}, {sum(per):.2f} g PLA ("
          + ", ".join(f"{n} {w:.2f} g" for n, w in zip(names, per)) + f"), {s['layers']} layers, {s['height']} mm tall")
    print(f"  first layers (mm): {lz[:4]} ... last {lz[-1]:.2f}")
    print(f"  tool selects in G-code (layer z -> T#): {changes_found}")
    dens = re.search(r'"sparse_infill_density":\s*"([^"]+)"', cfg)
    lh = re.search(r'"layer_height":\s*"([^"]+)"', cfg)
    print(f"  saved settings: layer_height {lh and lh.group(1)}, sparse_infill_density {dens and dens.group(1)}")
    expected = [(round(h, 2), k - 1) for k, (_, h, _) in enumerate(swaps, 2)]
    got = [(round(z_, 2), t) for z_, t in changes_found]
    ok = got == expected
    print("  filament changes: " + ("OK, " if ok else "MISMATCH, ")
          + f"expected {expected} (layer top z, T index), got {got}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
