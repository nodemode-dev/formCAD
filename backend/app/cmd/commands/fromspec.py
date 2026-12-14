import math
import re

from app.cmd.commands.solids import add_box
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

MATERIALS = {
    "steel": {"name": "Structural steel S355", "E": 210e9, "nu": 0.3, "rho": 7850.0, "yield": 355e6},
    "stainless": {"name": "Stainless steel 304", "E": 193e9, "nu": 0.29, "rho": 8000.0, "yield": 215e6},
    "aluminium": {"name": "Aluminium 6061-T6", "E": 69e9, "nu": 0.33, "rho": 2700.0, "yield": 276e6},
    "titanium": {"name": "Titanium Ti-6Al-4V", "E": 114e9, "nu": 0.34, "rho": 4430.0, "yield": 880e6},
    "abs": {"name": "ABS", "E": 2.3e9, "nu": 0.35, "rho": 1050.0, "yield": 40e6},
    "nylon": {"name": "Nylon PA12", "E": 1.7e9, "nu": 0.39, "rho": 1010.0, "yield": 48e6},
}
ALIASES = {"aluminum": "aluminium", "alu": "aluminium", "al": "aluminium", "stainless steel": "stainless", "ss": "stainless", "ti": "titanium", "pa12": "nylon", "pa": "nylon", "polyamide": "nylon"}
UNITS = {"n": 1.0, "kn": 1000.0, "kgf": 9.80665, "kg": 9.80665, "lbf": 4.4482216, "lb": 4.4482216}
LENGTHS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "inch": 25.4, "inches": 25.4}


def parse(text: str) -> dict:
    t = text.lower()
    out = {}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kn|n|kgf|kg|lbf|lb)\b", t)
    if m:
        out["force_n"] = float(m.group(1)) * UNITS[m.group(2)]
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm|m|in|inch|inches)\b(?!\w)", t)
    if m:
        out["reach_mm"] = float(m.group(1)) * LENGTHS[m.group(2)]
    m = re.search(r"safety(?: factor)?(?: of)?\s*(\d+(?:\.\d+)?)", t)
    if m:
        out["safety"] = float(m.group(1))
    for word in sorted(list(MATERIALS) + list(ALIASES), key=len, reverse=True):
        if re.search(r"\b%s\b" % re.escape(word), t):
            out["material"] = ALIASES.get(word, word)
            break
    return out


def size(force_n: float, reach_mm: float, material: str, safety: float = 2.0, ratio: float = 2.0) -> dict:
    mat = MATERIALS[material]
    allow = mat["yield"] / safety
    L = reach_mm * 1e-3
    b = (6.0 * force_n * L / (ratio * ratio * allow)) ** (1.0 / 3.0)
    b_mm = max(2.0, math.ceil(b * 1e3))
    h_mm = math.ceil(ratio * b_mm)
    bb, hh = b_mm * 1e-3, h_mm * 1e-3
    sigma = 6.0 * force_n * L / (bb * hh * hh)
    I = bb * hh ** 3 / 12.0
    defl = force_n * L ** 3 / (3.0 * mat["E"] * I)
    return {"width_mm": b_mm, "depth_mm": h_mm, "length_mm": reach_mm, "stress_mpa": sigma / 1e6, "allowable_mpa": allow / 1e6, "yield_mpa": mat["yield"] / 1e6,
            "safety_achieved": mat["yield"] / sigma, "tip_deflection_mm": defl * 1e3, "mass_kg": bb * hh * L * mat["rho"], "material": mat["name"]}


@command("partfromspec", aliases=("textpart",), group="solids", label="Part From Description", description="Make a cantilever bar sized for a load at a reach in a material, check its stress by hand and set up a static study to confirm it.", menu="Draw > Modeling > Part From Description")
def partfromspec_cmd(ctx):
    t = yield ctx.text("Describe the part, for example: 300 N at 150 mm in aluminium, safety 2")
    if t.kind != "text":
        return
    do_fromspec(ctx, {"text": t.value})


def do_fromspec(ctx, args):
    spec = parse(str(args.get("text") or ""))
    for k in ("force_n", "reach_mm", "material", "safety"):
        if args.get(k) is not None:
            spec[k] = args[k]
    spec.setdefault("safety", 2.0)
    spec["material"] = ALIASES.get(str(spec.get("material") or "steel").lower(), str(spec.get("material") or "steel").lower())
    if spec["material"] not in MATERIALS:
        raise CommandError("The material is one of %s." % ", ".join(MATERIALS))
    try:
        force, reach, safety = float(spec["force_n"]), float(spec["reach_mm"]), float(spec["safety"])
    except (KeyError, TypeError, ValueError):
        raise CommandError("Give the load and the reach, for example: 300 N at 150 mm.")
    if not (0.0 < force <= 1e7 and 1.0 <= reach <= 1e5 and 1.0 <= safety <= 20.0):
        raise CommandError("The load is up to 10 MN, the reach 1 mm to 100 m and the safety factor 1 to 20.")
    res = size(force, reach, spec["material"], safety)
    from app.sim import records

    from app.solid import surfwork as sw

    k = 1.0 / sw.scale(ctx.d)
    handle = add_box(ctx, [0.0, 0.0, 0.0], reach * k, res["width_mm"] * k, res["depth_mm"] * k)
    mat = MATERIALS[spec["material"]]
    d = ctx.d
    m = records.create(d, "material", {"E": mat["E"], "nu": mat["nu"], "rho": mat["rho"], "sigma_y": mat["yield"], "label": mat["name"]})
    fix = records.create(d, "fixture", {"type": "fixed", "select": {"plane": {"axis": "x", "value": 0.0}}})
    load = records.create(d, "load", {"type": "force", "value": force, "direction": [0, 0, -1], "select": {"plane": {"axis": "x", "value": reach * k}}})
    st = records.create(d, "study", {"type": "static", "label": "Check %s" % mat["name"], "geometry": {"body": handle}, "material": m["id"], "loads": [load["id"]], "fixtures": [fix["id"]], "mesh": {"maxh_mm": max(1.0, res["width_mm"] / 2.0)}})
    ctx.say("A %g x %g x %g mm %s bar carries %g N at %g mm at %.1f MPa (allowed %.1f, safety %.2f), with %.3g mm tip deflection by hand." % (
        reach, res["width_mm"], res["depth_mm"], mat["name"], force, reach, res["stress_mpa"], res["allowable_mpa"], res["safety_achieved"], res["tip_deflection_mm"]))
    ctx.say("Study %s is set up: run it to check the stress with finite elements." % st["id"])
    return {"handle": handle, "study": st["id"], "spec": {"force_n": force, "reach_mm": reach, "material": spec["material"], "safety": safety}, **res}


@executes("partfromspec")
def partfromspec_exec(ctx, args):
    return do_fromspec(ctx, args)
