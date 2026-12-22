MATERIALS = {
    "concrete": {"name": "Concrete", "thickness": 0.20, "k": 1.95, "rho": 2240.0, "cp": 900.0},
    "insulation_wall": {"name": "Wall insulation", "thickness": 0.10, "k": 0.035, "rho": 30.0, "cp": 1400.0},
    "insulation_roof": {"name": "Roof insulation", "thickness": 0.15, "k": 0.035, "rho": 30.0, "cp": 1400.0},
    "insulation_floor": {"name": "Floor insulation", "thickness": 0.05, "k": 0.035, "rho": 30.0, "cp": 1400.0},
    "timber": {"name": "Timber door", "thickness": 0.05, "k": 0.13, "rho": 500.0, "cp": 1600.0},
}

CONSTRUCTIONS = {
    "ExteriorWall": ("Exterior wall", ["concrete", "insulation_wall"]),
    "UndergroundWall": ("Underground wall", ["concrete", "insulation_wall"]),
    "InteriorWall": ("Interior wall", ["concrete"]),
    "Roof": ("Roof", ["insulation_roof", "concrete"]),
    "Ceiling": ("Interior floor", ["concrete"]),
    "InteriorFloor": ("Interior floor", ["concrete"]),
    "SlabOnGrade": ("Ground floor", ["insulation_floor", "concrete"]),
    "RaisedFloor": ("Exposed floor", ["insulation_floor", "concrete"]),
    "Door": ("Door", ["timber"]),
}

GLAZING = {"name": "Double glazing", "u": 1.4, "shgc": 0.4, "vt": 0.6}
FILMS = {"ExteriorWall": 0.17, "UndergroundWall": 0.17, "InteriorWall": 0.26, "Roof": 0.14, "Ceiling": 0.27, "InteriorFloor": 0.27, "SlabOnGrade": 0.21, "RaisedFloor": 0.21, "Door": 0.17}


LIBRARY = (
    (("mineral wool", "glass wool", "rock wool", "stone wool", "insulation", "eps", "xps"), 0.035, 30.0, 1400.0), (("pir", "pur", "polyurethane"), 0.023, 30.0, 1400.0), (("wood fibre", "cellulose"), 0.040, 160.0, 2100.0),
    (("plasterboard", "gypsum"), 0.25, 900.0, 1000.0), (("plaster",), 0.57, 1300.0, 1000.0), (("render", "mortar", "screed"), 1.0, 1800.0, 1000.0), (("brick",), 0.77, 1700.0, 800.0),
    (("block",), 0.51, 1400.0, 1000.0), (("concrete",), 2.0, 2400.0, 1000.0), (("stone", "granite", "marble"), 2.8, 2600.0, 1000.0), (("tile", "ceramic"), 1.3, 2300.0, 840.0),
    (("timber", "wood", "plywood", "osb", "chipboard"), 0.13, 500.0, 1600.0), (("steel",), 50.0, 7800.0, 450.0), (("aluminium", "aluminum"), 160.0, 2800.0, 880.0), (("glass",), 1.0, 2500.0, 750.0),
    (("bitumen", "asphalt", "membrane"), 0.23, 1100.0, 1000.0), (("air", "cavity"), 0.28, 1.2, 1008.0), (("soil", "gravel", "sand"), 2.0, 1950.0, 1045.0), (("roof covering",), 1.0, 2000.0, 800.0),
)
SURFACES = {"wall": 0.17, "slab": 0.21, "roof": 0.14, "ceiling": 0.27}


def data_of(layer: dict) -> dict:
    name = str(layer.get("material") or "").lower()
    k, rho, cp = next(((k, rho, cp) for words, k, rho, cp in LIBRARY if any(w in name for w in words)), (1.0, 1500.0, 1000.0))
    return {"name": str(layer.get("material") or "Material"), "thickness": float(layer["thickness"]) / 1000.0, "k": float(layer.get("k") or k), "rho": float(layer.get("rho") or rho), "cp": float(layer.get("cp") or cp)}


def u_of_layers(layers: list, kind: str) -> float:
    rows = [data_of(l) for l in layers]
    return round(1.0 / (SURFACES.get(kind, 0.17) + sum(r["thickness"] / r["k"] for r in rows)), 3)


def key(surface_type: str) -> str:
    return CONSTRUCTIONS[surface_type][0].replace(" ", "-").lower()


def u_value(surface_type: str) -> float:
    name, layers = CONSTRUCTIONS[surface_type]
    r = FILMS.get(surface_type, 0.17) + sum(MATERIALS[m]["thickness"] / MATERIALS[m]["k"] for m in layers)
    return 1.0 / r
