"""Bambu Studio print jobs, headless: a project (.bambu.3mf) and a sliced job (.<printer>.gcode.3mf).

    build_job(objs, filaments, out_dir, name, layer=0.08, first=0.16, infill="100%",
              changes=[(z, filament_no)], object_filament={"key": 2})

objs: [(name, trimesh)] in plate coordinates (mm, bed origin at the corner), filaments:
[(label, "#rrggbb")] in AMS order, changes: filament changes before the layer whose top is z
(HueForge swaps), object_filament: objects printed in a filament other than 1.
Printer, presets and CLI plumbing come from the maker hub's tools/bambu/slice.py.
"""
from __future__ import annotations

import importlib.util
import json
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
    """Bambu's per-layer filament changes (type 2 = tool change, before the layer at top_z)."""
    rows = "".join(f'<layer top_z="{h:.2f}" type="2" extruder="{k}" color="{c}" extra="" gcode="tool_change"/>\n'
                   for h, k, c in changes)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n<plate>\n'
            f'<plate_info id="{plate}"/>\n{rows}<mode value="MultiAsSingle"/>\n</plate>\n</custom_gcodes_per_layer>\n')


def run_cli(args, cwd):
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


def build_job(objs, filaments, out_dir: Path, name: str, layer=0.08, first=0.16, infill="100%",
              infill_pattern="zig-zag", changes=(), object_filament=None, printer=None, extra=None, groups=None):
    object_filament = object_filament or {}
    idx = bs.index_presets()
    printer, why = bs.pick_printer(printer)
    machine = bs.flatten(idx, printer)
    fine = [n for n in bs.compatible(idx, "process", printer) if n.startswith(f"{layer:.2f}mm ")]
    process_name = sorted(fine, key=len)[0] if fine else bs.pick_process(idx, printer, layer)
    process = bs.flatten(idx, process_name)
    fil_name = bs.pick_filament(idx, "PLA", printer)
    settings = {"layer_height": f"{layer:g}", "initial_layer_print_height": f"{first:g}",
                "sparse_infill_density": infill, "sparse_infill_pattern": infill_pattern, **(extra or {})}
    for k, v in settings.items():
        if k not in process:
            sys.exit(f"process preset has no {k}")
        process[k] = [v] * len(process[k]) if isinstance(process[k], list) else v
    process["curr_bed_type"] = idx.get(machine["printer_model"], {}).get("default_bed_type") or "Textured PEI Plate"
    nf = len(filaments)
    cols = [c for _, c in filaments]

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        plain = tmp / "plain.3mf"
        write_3mf(plain, objs, groups)
        json.dump(machine, open(tmp / "machine.json", "w"))
        json.dump(process, open(tmp / "process.json", "w"))
        fpaths = []
        for i, c in enumerate(cols, 1):
            f = bs.flatten(idx, fil_name)
            f["filament_colour"] = [c]
            f["filament_settings_id"] = [fil_name]
            p = tmp / f"filament{i}.json"
            json.dump(f, open(p, "w"))
            fpaths.append(str(p))
        common = ["--load-settings", f"{tmp / 'machine.json'};{tmp / 'process.json'}", "--load-filaments", ";".join(fpaths)]
        # The CLI cannot re-slice a project it exported unsliced ("No valid nozzle"), so: slice the plain
        # 3MF, turn that into the deliverable (G-code dropped, settings fixed, changes added), slice again.
        w1 = tmp / "w1"; w1.mkdir()
        run_cli(["--outputdir", str(w1), "--slice", "0", "--arrange", "0", "--orient", "0",
                 "--export-3mf", "first.gcode.3mf", *common, str(plain)], w1)
        final = out_dir / f"{name}.bambu.3mf"
        with zipfile.ZipFile(w1 / "first.gcode.3mf") as zi, zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as zo:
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
                    data = _set_object_filaments(data.decode(), object_filament)
                    model_settings = data
                zo.writestr(item, data)
            if changes:
                zo.writestr("Metadata/custom_gcode_per_layer.xml",
                            custom_gcode_xml([(h, k, cols[k - 1]) for h, k in changes]))
        w2 = tmp / "w2"; w2.mkdir()
        run_cli(["--outputdir", str(w2), "--slice", "0", "--export-3mf", "out.gcode.3mf", str(final.resolve())], w2)
        gout = out_dir / f"{name}.{bs.short(printer)}.gcode.3mf"
        (w2 / "out.gcode.3mf").replace(gout)

    # read back what the G-code does
    with zipfile.ZipFile(gout) as z:
        g = z.read("Metadata/plate_1.gcode").decode(errors="replace")
    s = bs.summarise(gout)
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
    return dict(model_settings=model_settings if object_filament else None, project=final, gcode=gout, printer=printer, why=why, process=process_name, settings=settings,
                time=s["time"], layers=s["layers"], height=s["height"], grams=per, tool_changes=tools)
