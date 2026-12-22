"""Bambu Studio print jobs, headless: a project (.bambu.3mf) and a sliced job (.<printer>.gcode.3mf).

    build_job(objs, filaments, out_dir, name, layer=0.08, first=0.16, infill="100%",
              changes=[(z, filament_no)], object_filament={"key": 2})

objs: [(name, trimesh)] in plate coordinates (mm, bed origin at the corner), filaments:
[(label, "#rrggbb")] in AMS order, changes: filament changes before the layer whose top is z
(HueForge swaps), object_filament: objects printed in a filament other than 1.
Printer, presets and CLI plumbing come from the maker hub's tools/bambu/slice.py.

    build_project(plates, filaments, out_dir, name, ...)

The same, but every plate of one project: plates = [{"name", "objs", "groups", "changes",
"object_filament", "object_settings"}]. One .bambu.3mf with a plate per print, sliced into one
.gcode.3mf; per-object settings (layer height, infill, walls) let a plate differ from the rest.
"""
from __future__ import annotations

import html
import importlib.util
import json
import math
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from cut_puzzle import write_3mf

HUB_SLICE = Path.home() / "src/solidcraft/tools/bambu/slice.py"
_spec = importlib.util.spec_from_file_location("hub_slice", HUB_SLICE)
bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bs)


def custom_gcode_xml(changes, plate=1):
    """Bambu's per-layer filament changes (type 2 = tool change, before the layer at top_z).
    changes: [(z, filament, colour)] for plate 1, or {plate number: [(z, filament, colour)]}."""
    per = changes if isinstance(changes, dict) else {plate: changes}
    out = ['<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n']
    for n, ch in sorted(per.items()):
        if not ch:
            continue
        rows = "".join(f'<layer top_z="{h:.2f}" type="2" extruder="{k}" color="{c}" extra="" gcode="tool_change"/>\n'
                       for h, k, c in ch)
        out.append(f'<plate>\n<plate_info id="{n}"/>\n{rows}<mode value="MultiAsSingle"/>\n</plate>\n')
    out.append('</custom_gcodes_per_layer>\n')
    return "".join(out)


def run_cli(args, cwd):
    # Paths must be absolute: once AppKit starts (it does, to render thumbnails), the CLI's working
    # directory becomes the app bundle's Resources folder.
    r = subprocess.run([str(bs.EXE), "--debug", "1", *args], capture_output=True, text=True, cwd=cwd)
    res = json.load(open(Path(cwd) / "result.json")) if (Path(cwd) / "result.json").exists() else {}
    if r.returncode != 0 or res.get("return_code", 0) != 0:
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-10:])
        sys.exit(f"Bambu Studio failed: {res.get('error_string', '')}\n{tail}")
    return res


def _set_object_filaments(xml: str, object_filament: dict) -> str:
    """model_settings.config: <object id><metadata key="name" value=N/><metadata key="extruder" value=k/>."""
    def fix(m):
        block = m.group(0)
        nm = re.search(r'<metadata key="name" value="([^"]*)"', block)
        if nm and nm.group(1) in object_filament:
            block = re.sub(r'(<object id="\d+">\s*<metadata key="name" value="[^"]*"/>\s*<metadata key="extruder" value=")\d+',
                           lambda mm: mm.group(1) + str(object_filament[nm.group(1)]), block, count=1)
        return block
    xml = re.sub(r'<object id="\d+">.*?</object>', fix, xml, flags=re.S)

    def fix_part(m):  # a part of a multi-part object: its own extruder line
        block = m.group(0)
        nm = re.search(r'<metadata key="name" value="([^"]*)"/>', block)
        if not nm or nm.group(1) not in object_filament:
            return block
        block = re.sub(r'\s*<metadata key="extruder" value="\d+"/>', "", block)
        return block.replace(nm.group(0), nm.group(0) + f'\n      <metadata key="extruder" value="{object_filament[nm.group(1)]}"/>', 1)
    return re.sub(r'<part id="\d+".*?</part>', fix_part, xml, flags=re.S)


def _presets(layer, first, infill, infill_pattern, printer, extra):
    idx = bs.index_presets()
    printer, why = bs.pick_printer(printer)
    machine = bs.flatten(idx, printer)
    fine = [n for n in bs.compatible(idx, "process", printer) if n.startswith(f"{layer:.2f}mm ")]
    process_name = sorted(fine, key=len)[0] if fine else bs.pick_process(idx, printer, layer)
    process = bs.flatten(idx, process_name)
    settings = {"layer_height": f"{layer:g}", "initial_layer_print_height": f"{first:g}",
                "sparse_infill_density": infill, "sparse_infill_pattern": infill_pattern, **(extra or {})}
    for k, v in settings.items():
        if k not in process:
            sys.exit(f"process preset has no {k}")
        process[k] = [v] * len(process[k]) if isinstance(process[k], list) else v
    process["curr_bed_type"] = idx.get(machine["printer_model"], {}).get("default_bed_type") or "Textured PEI Plate"
    return dict(idx=idx, printer=printer, why=why, machine=machine, process=process, process_name=process_name,
                settings=settings, fil_name=bs.pick_filament(idx, "PLA", printer))


def _settings_args(tmp: Path, ps, cols):
    json.dump(ps["machine"], open(tmp / "machine.json", "w"))
    json.dump(ps["process"], open(tmp / "process.json", "w"))
    fpaths = []
    for i, c in enumerate(cols, 1):
        f = bs.flatten(ps["idx"], ps["fil_name"])
        f["filament_colour"] = [c]
        f["filament_settings_id"] = [ps["fil_name"]]
        p = tmp / f"filament{i}.json"
        json.dump(f, open(p, "w"))
        fpaths.append(str(p))
    return ["--load-settings", f"{tmp / 'machine.json'};{tmp / 'process.json'}", "--load-filaments", ";".join(fpaths)]


def _make_project(sliced: Path, final: Path, nf, object_filament, custom_xml):
    """The first pass's export, made into the deliverable project: G-code dropped, no prime tower,
    every filament on nozzle 1, object/part filaments and filament changes added."""
    model_settings = None
    with zipfile.ZipFile(sliced) as zi, zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            fn = item.filename
            if fn == "Metadata/custom_gcode_per_layer.xml" or fn.endswith((".gcode", ".gcode.md5", ".md5")):
                continue
            data = zi.read(fn)
            if fn == "Metadata/project_settings.config":
                cfg = json.loads(data)
                # no prime tower (its default spot is outside the second nozzle's reach on the X2D);
                # every filament on nozzle 1 through the AMS
                cfg["enable_prime_tower"] = "0"
                cfg["filament_map_mode"] = "Manual"
                cfg["filament_map"] = ["1"] * nf
                if "filament_nozzle_map" in cfg:
                    cfg["filament_nozzle_map"] = [cfg["filament_nozzle_map"][0]] * nf
                data = json.dumps(cfg, indent=4)
            if fn == "Metadata/model_settings.config" and object_filament:
                data = model_settings = _set_object_filaments(data.decode(), object_filament)
            zo.writestr(item, data)
        if custom_xml:
            zo.writestr("Metadata/custom_gcode_per_layer.xml", custom_xml)
    return model_settings


def read_plate(gout: Path, n=1):
    """Time, grams per filament, layers, height and the filament changes [(layer z, T#)] of plate n."""
    with zipfile.ZipFile(gout) as z:
        g = z.read(f"Metadata/plate_{n}.gcode").decode(errors="replace")
    get = lambda pat: (re.search(pat, g) or [None, "?"])[1]
    layer_z, tools = [], []
    for line in g.splitlines():
        if line.startswith("; Z_HEIGHT:") or line.startswith(";Z:"):
            layer_z.append(float(line.split(":")[1]))
        m = re.match(r"^\s*T(\d+)\b", line)
        if m and layer_z and int(m.group(1)) < 16:  # T65279/T65535 = unload at the end
            t = int(m.group(1))
            if (tools[-1][1] if tools else 0) != t:
                tools.append((round(layer_z[-1], 2), t))
    grams = re.search(r"total filament weight \[g\] : ([\d.,]+)", g)
    per = [float(x) for x in grams.group(1).split(",")] if grams else []
    return dict(time=get(r"total estimated time: ([^\n]+)"), layers=get(r"total layer number: (\d+)"),
                height=get(r"max_z_height: ([\d.]+)"), grams=per, tool_changes=tools,
                layer_heights=sorted({round(b - a, 2) for a, b in zip(layer_z, layer_z[1:])}))


def build_job(objs, filaments, out_dir: Path, name: str, layer=0.08, first=0.16, infill="100%",
              infill_pattern="zig-zag", changes=(), object_filament=None, printer=None, extra=None, groups=None):
    object_filament = object_filament or {}
    ps = _presets(layer, first, infill, infill_pattern, printer, extra)
    cols = [c for _, c in filaments]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        plain = tmp / "plain.3mf"
        write_3mf(plain, objs, groups)
        common = _settings_args(tmp, ps, cols)
        # The CLI cannot re-slice a project it exported unsliced ("No valid nozzle"), so: slice the plain
        # 3MF, turn that into the deliverable (G-code dropped, settings fixed, changes added), slice again.
        w1 = tmp / "w1"; w1.mkdir()
        run_cli(["--outputdir", str(w1), "--slice", "0", "--arrange", "0", "--orient", "0",
                 "--export-3mf", "first.gcode.3mf", *common, str(plain)], w1)
        final = out_dir / f"{name}.bambu.3mf"
        model_settings = _make_project(w1 / "first.gcode.3mf", final, len(cols), object_filament,
                                       custom_gcode_xml([(h, k, cols[k - 1]) for h, k in changes]) if changes else None)
        w2 = tmp / "w2"; w2.mkdir()
        run_cli(["--outputdir", str(w2), "--slice", "0", "--export-3mf", "out.gcode.3mf", str(final.resolve())], w2)
        gout = out_dir / f"{name}.{bs.short(ps['printer'])}.gcode.3mf"
        (w2 / "out.gcode.3mf").replace(gout)
    return dict(model_settings=model_settings, project=final, gcode=gout, printer=ps["printer"], why=ps["why"],
                process=ps["process_name"], settings=ps["settings"], **read_plate(gout, 1))


# ---------------------------------------------------------------- one project, a plate per print
PLATE_GAP = 1 / 5   # Bambu Studio lays plates out in a grid, (1 + this) bed sizes apart


def plate_origin(i, n, bed):
    """Where plate i (0-based) of n sits in Bambu Studio's world coordinates (its PartPlateList)."""
    v = math.sqrt(n)
    cols = int(round(v)) + (1 if v > round(v) else 0)
    return (i % cols) * bed[0] * (1 + PLATE_GAP), -(i // cols) * bed[1] * (1 + PLATE_GAP)


def _model_settings_xml(objects, plates):
    """objects: [(3MF object id, name, {setting: value})]; plates: [(name, [object ids])]."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
    for oid, nm, sets in objects:
        out.append(f'  <object id="{oid}">\n    <metadata key="name" value="{html.escape(nm)}"/>\n'
                   '    <metadata key="extruder" value="1"/>\n')
        out += [f'    <metadata key="{k}" value="{html.escape(str(v))}"/>\n' for k, v in sets.items()]
        out.append("  </object>\n")
    for n, (pname, ids) in enumerate(plates, 1):
        out.append(f'  <plate>\n    <metadata key="plater_id" value="{n}"/>\n'
                   f'    <metadata key="plater_name" value="{html.escape(pname)}"/>\n    <metadata key="locked" value="false"/>\n')
        out += [f'    <model_instance>\n      <metadata key="object_id" value="{oid}"/>\n'
                '      <metadata key="instance_id" value="0"/>\n    </model_instance>\n' for oid in ids]
        out.append("  </plate>\n")
    out.append("</config>\n")
    return "".join(out)


def build_project(plates, filaments, out_dir: Path, name: str, layer=0.08, first=0.16, infill="100%",
                  infill_pattern="zig-zag", printer=None, extra=None, bed=(256.0, 256.0)):
    """Every plate in one Bambu Studio project (<name>.bambu.3mf) and one sliced file
    (<name>.<printer>.gcode.3mf). Each plate: {"name", "objs": [(name, trimesh)] on a single bed
    (origin at the bed's corner), "groups", "changes": [(z, filament)], "object_filament",
    "object_settings": {object name: {setting: value}}}. Object names must be unique across plates.
    Returns {"project", "gcode", "printer", "process", "settings", "plates": [read_plate per plate]}."""
    ps = _presets(layer, first, infill, infill_pattern, printer, extra)
    cols = [c for _, c in filaments]
    objs, groups, object_filament, top = [], {}, {}, []   # top: (name, settings, plate index)
    for i, pl in enumerate(plates):
        ox, oy = plate_origin(i, len(plates), bed)
        objs += [(nm, m.copy().apply_translation((ox, oy, 0))) for nm, m in pl["objs"]]
        groups.update(pl.get("groups") or {})
        object_filament.update(pl.get("object_filament") or {})
        grouped = {p for parts in (pl.get("groups") or {}).values() for p in parts}
        top += [(nm, (pl.get("object_settings") or {}).get(nm, {}), i)
                for nm in [nm for nm, _ in pl["objs"] if nm not in grouped] + list(pl.get("groups") or {})]
    names = [nm for nm, _ in objs] + list(groups)
    if len(set(names)) != len(names):
        sys.exit("build_project: object names must be unique across plates")
    # write_3mf numbers the objects 1.. in order, then the groups after them
    ids = {nm: k for k, nm in enumerate(names, 1)}
    ms = _model_settings_xml([(ids[nm], nm, sets) for nm, sets, _ in top],
                             [(pl["name"], [ids[nm] for nm, _, i in top if i == k]) for k, pl in enumerate(plates)])
    custom = {k: [(h, f, cols[f - 1]) for h, f in pl.get("changes") or ()] for k, pl in enumerate(plates, 1)}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        plain = tmp / "plain.3mf"
        write_3mf(plain, objs, groups)
        with zipfile.ZipFile(plain, "a", zipfile.ZIP_DEFLATED) as z:
            z.writestr("Metadata/model_settings.config", ms)
        common = _settings_args(tmp, ps, cols)
        w1 = tmp / "w1"; w1.mkdir()
        run_cli(["--outputdir", str(w1), "--slice", "0", "--arrange", "0", "--orient", "0",
                 "--export-3mf", "first.gcode.3mf", *common, str(plain)], w1)
        final = out_dir / f"{name}.bambu.3mf"
        _make_project(w1 / "first.gcode.3mf", final, len(cols), object_filament,
                      custom_gcode_xml(custom) if any(custom.values()) else None)
        w2 = tmp / "w2"; w2.mkdir()
        run_cli(["--outputdir", str(w2), "--slice", "0", "--export-3mf", "out.gcode.3mf", str(final.resolve())], w2)
        gout = out_dir / f"{name}.{bs.short(ps['printer'])}.gcode.3mf"
        (w2 / "out.gcode.3mf").replace(gout)
    return dict(project=final, gcode=gout, printer=ps["printer"], why=ps["why"], process=ps["process_name"],
                settings=ps["settings"], plates=[read_plate(gout, n) for n in range(1, len(plates) + 1)])


def printable_box(printer=None, bed=(256.0, 256.0)):
    """(x0, y0, x1, y1) that every nozzle of the printer can reach: the X2D's second nozzle can't reach
    x < 20.5, and the slicer refuses G-code there ("unprintable area of multi-extruder printers")."""
    try:
        idx = bs.index_presets()
        m = bs.flatten(idx, bs.pick_printer(printer)[0])
        areas = m.get("extruder_printable_area") or [",".join(m["printable_area"])]
    except Exception:
        return (0.0, 0.0, bed[0], bed[1])
    box = [0.0, 0.0, bed[0], bed[1]]
    for a in areas:
        pts = [tuple(float(v) for v in p.strip().split("x")) for p in a.split(",")]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        box = [max(box[0], min(xs)), max(box[1], min(ys)), min(box[2], max(xs)), min(box[3], max(ys))]
    return tuple(box)
