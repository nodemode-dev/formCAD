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


def key(surface_type: str) -> str:
    return CONSTRUCTIONS[surface_type][0].replace(" ", "-").lower()


def u_value(surface_type: str) -> float:
    name, layers = CONSTRUCTIONS[surface_type]
    r = FILMS.get(surface_type, 0.17) + sum(MATERIALS[m]["thickness"] / MATERIALS[m]["k"] for m in layers)
    return 1.0 / r
