import math


def box(w: float, d: float, h: float, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> tuple:
    return [(x - w / 2.0, y - d / 2.0), (x + w / 2.0, y - d / 2.0), (x + w / 2.0, y + d / 2.0), (x - w / 2.0, y + d / 2.0)], z, h


def oval(w: float, d: float, h: float, x: float = 0.0, y: float = 0.0, z: float = 0.0, n: int = 28) -> tuple:
    return [(x + w / 2.0 * math.cos(2.0 * math.pi * i / n), y + d / 2.0 * math.sin(2.0 * math.pi * i / n)) for i in range(n)], z, h


def soft(w: float, d: float, h: float, r: float, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> tuple:
    r = min(r, w / 2.0 - 1.0, d / 2.0 - 1.0)
    ring = []
    for cx, cy, a0 in ((1, -1, -90), (1, 1, 0), (-1, 1, 90), (-1, -1, 180)):
        for k in range(5):
            a = math.radians(a0 + 22.5 * k)
            ring.append((x + cx * (w / 2.0 - r) + r * math.cos(a), y + cy * (d / 2.0 - r) + r * math.sin(a)))
    return ring, z, h


def legs(w: float, d: float, h: float, t: float = 40.0) -> list:
    return [box(t, t, h, sx * (w / 2.0 - t), sy * (d / 2.0 - t)) for sx in (-1, 1) for sy in (-1, 1)]


def chair(p):
    w, d, s = p["width"], p["depth"], p["seat"]
    return [soft(w, d, 45, 40, 0, 0, s - 45), soft(w, 40, 420, 15, 0, d / 2.0 - 20, s), *legs(w, d, s - 45, 35)]


def office_chair(p):
    w, s = p["width"], p["seat"]
    return [soft(w, w, 80, 60, 0, 0, s - 80), soft(w * 0.85, 60, 550, 25, 0, w / 2.0 - 30, s + 60), oval(60, 60, s - 160, 0, 0, 80), oval(w * 1.1, w * 1.1, 60, 0, 0, 20), box(60, w * 0.6, 40, -w / 2.0, 0, s + 180), box(60, w * 0.6, 40, w / 2.0, 0, s + 180), box(40, 40, 180, -w / 2.0, 0, s), box(40, 40, 180, w / 2.0, 0, s)]


def desk(p):
    w, d, h = p["width"], p["depth"], p["height"]
    return [box(w, d, 25, 0, 0, h - 25), box(25, d - 50, h - 25, -w / 2.0 + 13, 0), box(25, d - 50, h - 25, w / 2.0 - 13, 0), box(w - 50, 18, 350, 0, d / 2.0 - 60, h - 375)]


def sofa(p):
    w, d = p["width"], p["depth"]
    n = max(1, int(round((w - 300) / 700.0)))
    c = (w - 300.0) / n
    return [box(w, d, 220, 0, 0, 60), soft(150, d, 360, 40, -w / 2.0 + 75, 0, 280), soft(150, d, 360, 40, w / 2.0 - 75, 0, 280), soft(w - 300, 220, 560, 40, 0, d / 2.0 - 110, 280), *[soft(c - 10, d - 230, 150, 40, -w / 2.0 + 150 + c * (i + 0.5), -110, 280) for i in range(n)]]


def wardrobe(p):
    w, d, h = p["width"], p["depth"], p["height"]
    n = max(1, int(round(w / 500.0)))
    return [box(w, d - 20, h, 0, 10), *[box(w / n - 4, 18, h - 80, -w / 2.0 + w / n * (i + 0.5), -d / 2.0 + 9, 70) for i in range(n)]]


def shelves(p):
    w, d, h = p["width"], p["depth"], p["height"]
    n = max(1, int(round(h / 380.0)))
    return [box(20, d, h, -w / 2.0 + 10, 0), box(20, d, h, w / 2.0 - 10, 0), box(w - 40, 8, h, 0, d / 2.0 - 4), *[box(w - 40, d - 8, 20, 0, -4, (h - 20) / n * i) for i in range(n + 1)]]


def wc(p):
    d = p["depth"]
    return [soft(200, d * 0.55, 330, 60, 0, 40), oval(360, d * 0.68, 70, 0, -d * 0.14, 330), box(380, 180, 400, 0, d / 2.0 - 90, 400), box(240, 180, 400, 0, d / 2.0 - 90)]


def basin(p):
    w, d, h = p["width"], p["depth"], p["height"]
    return [soft(w, d, 40, 60, 0, 0, h - 180), soft(w, 90, 140, 20, 0, d / 2.0 - 45, h - 140), soft(w, 40, 140, 15, 0, -d / 2.0 + 20, h - 140), soft(40, d, 140, 15, -w / 2.0 + 20, 0, h - 140), soft(40, d, 140, 15, w / 2.0 - 20, 0, h - 140), oval(160, 160, h - 180, 0, d / 6.0), oval(35, 35, 160, 0, d / 2.0 - 45, h)]


def bath(p):
    w, d, h = p["length"], p["width"], p["height"]
    return [box(w, d, 120), box(w, 60, h - 120, 0, -d / 2.0 + 30, 120), box(w, 60, h - 120, 0, d / 2.0 - 30, 120), box(90, d, h - 120, -w / 2.0 + 45, 0, 120), box(60, d, h - 120, w / 2.0 - 30, 0, 120), oval(35, 35, 180, -w / 2.0 + 45, 0, h)]


def shower(p):
    w, d = p["width"], p["depth"]
    return [box(w, d, 40), box(w, 30, 40, 0, -d / 2.0 + 15, 40), box(w, 30, 40, 0, d / 2.0 - 15, 40), box(30, d, 40, -w / 2.0 + 15, 0, 40), box(30, d, 40, w / 2.0 - 15, 0, 40), box(10, d - 40, 1960, w / 2.0 - 5, 0, 80), oval(30, 30, 1960, -w / 2.0 + 60, d / 2.0 - 60, 80), oval(220, 220, 20, -w / 2.0 + 170, d / 2.0 - 170, 2020)]


def kitchen_unit(p):
    w, d, h = p["width"], p["depth"], p["height"]
    return [box(w, d - 60, 100, 0, 30), box(w, d - 40, h - 140, 0, 20, 100), box(w - 4, 18, h - 150, 0, -d / 2.0 + 29, 105), box(w, d, 40, 0, 0, h - 40)]


def kitchen_sink(p):
    w, d, h = p["width"], p["depth"], p["height"]
    a, b = w * 0.45, d * 0.6
    top = h - 40
    return [box(w, d - 60, 100, 0, 30), box(w, d - 40, h - 320, 0, 20, 100), box(w - 4, 18, h - 150, 0, -d / 2.0 + 29, 105), box((w - a) / 2.0, d, 40, -(w + a) / 4.0, 0, top), box((w - a) / 2.0, d, 40, (w + a) / 4.0, 0, top), box(a, (d - b) / 2.0, 40, 0, -(d + b) / 4.0, top), box(a, (d - b) / 2.0, 40, 0, (d + b) / 4.0, top), oval(35, 35, 260, 0, d / 2.0 - 60, h)]


def hob(p):
    w, d, h = p["width"], p["depth"], p["height"]
    r = min(w, d) * 0.3
    return [box(w, d - 40, h - 20, 0, 20), box(w - 20, 18, h - 240, 0, -d / 2.0 + 29, 120), box(w, d, 20, 0, 0, h - 20), *[oval(r, r, 6, sx * w / 4.0, sy * d / 4.5, h) for sx in (-1, 1) for sy in (-1, 1)]]


def fridge(p):
    w, d, h = p["width"], p["depth"], p["height"]
    return [box(w, d - 40, h, 0, 20), box(w, 38, h * 0.32, 0, -d / 2.0 + 19, 40), box(w, 38, h * 0.62, 0, -d / 2.0 + 19, h * 0.32 + 60), box(25, 30, 400, w / 2.0 - 40, -d / 2.0 - 15, h * 0.32 + 80)]


def washer(p):
    w, d, h = p["width"], p["depth"], p["height"]
    return [box(w, d - 20, h, 0, 10), box(w - 40, 18, h - 160, 0, -d / 2.0 + 9, 40)]


def round_table(p):
    w, h = p["width"], p["height"]
    return [oval(w, w, 30, 0, 0, h - 30, 40), oval(90, 90, h - 50, 0, 0, 20), oval(w * 0.5, w * 0.5, 20)]


def meeting(p):
    w, d, h = p["width"], p["depth"], p["height"]
    n = max(1, int((w - 200) / 700.0))
    out = [soft(w, d, 30, 150, 0, 0, h - 30), box(80, d * 0.5, h - 30, -w * 0.3, 0), box(80, d * 0.5, h - 30, w * 0.3, 0)]
    for side in (-1, 1):
        for i in range(n):
            x = -w / 2.0 + w / n * (i + 0.5)
            y = side * (d / 2.0 + 180)
            out += [soft(450, 450, 60, 60, x, y, 400), soft(430, 40, 400, 15, x, y + side * 200, 460), oval(50, 50, 400, x, y)]
    return out


def radiator(p):
    w, h = p["width"], p["height"]
    n = max(2, int(w / 100.0))
    return [box(w, 25, h, 0, -30, 120), box(w, 25, h, 0, 30, 120), *[box(12, 36, h - 60, -w / 2.0 + w / n * (i + 0.5), 0, 150) for i in range(n)]]


def tree(p):
    w, h = p["width"], p["height"]
    return [oval(w * 0.08, w * 0.08, h * 0.4), *[oval(w * f, w * f, h * 0.15, 0, 0, h * z) for f, z in ((0.7, 0.4), (1.0, 0.55), (0.85, 0.7), (0.45, 0.85))]]


def car(p):
    w, d = p["length"], p["width"]
    return [soft(w, d, 500, 250, 0, 0, 250), soft(w * 0.5, d * 0.9, 550, 200, -w * 0.05, 0, 750), *[box(620, 220, 620, sx * w * 0.31, sy * (d / 2.0 - 110)) for sx in (-1, 1) for sy in (-1, 1)]]


F, S, K, A, P, V = "IfcFurniture", "IfcSanitaryTerminal", "IfcFurniture", "IfcElectricAppliance", "IfcGeographicElement", "IfcVehicle"
KIT = {
    "chair": ("Chair", "Seating", F, chair, {"width": (450, 350, 700), "depth": (450, 350, 700), "seat": (450, 350, 800)}),
    "office_chair": ("Office chair", "Seating", F, office_chair, {"width": (520, 400, 800), "seat": (480, 380, 700)}),
    "sofa": ("Sofa", "Seating", F, sofa, {"width": (2100, 900, 4000), "depth": (900, 700, 1200)}),
    "desk": ("Desk", "Tables", F, desk, {"width": (1600, 800, 2400), "depth": (800, 500, 1200), "height": (740, 600, 1300)}),
    "round_table": ("Round table", "Tables", F, round_table, {"width": (1100, 500, 2400), "height": (740, 400, 1200)}),
    "meeting_table": ("Meeting table with chairs", "Tables", F, meeting, {"width": (2800, 1200, 8000), "depth": (1200, 800, 2000), "height": (740, 600, 1100)}),
    "wardrobe": ("Wardrobe", "Storage", F, wardrobe, {"width": (1500, 400, 4000), "depth": (600, 350, 800), "height": (2200, 1000, 2800)}),
    "shelves": ("Shelves", "Storage", F, shelves, {"width": (900, 300, 3000), "depth": (300, 150, 700), "height": (2000, 400, 2800)}),
    "wc": ("Toilet", "Bathroom", S, wc, {"depth": (680, 500, 800)}),
    "basin": ("Washbasin", "Bathroom", S, basin, {"width": (600, 350, 1400), "depth": (480, 300, 650), "height": (850, 600, 1000)}),
    "bath": ("Bath", "Bathroom", S, bath, {"length": (1700, 1200, 2200), "width": (750, 600, 1200), "height": (560, 400, 800)}),
    "shower": ("Shower", "Bathroom", S, shower, {"width": (900, 700, 1800), "depth": (900, 700, 1400)}),
    "kitchen_unit": ("Kitchen unit", "Kitchen", K, kitchen_unit, {"width": (600, 150, 1200), "depth": (600, 350, 900), "height": (900, 700, 1100)}),
    "kitchen_sink": ("Kitchen sink", "Kitchen", S, kitchen_sink, {"width": (800, 500, 1500), "depth": (600, 450, 900), "height": (900, 700, 1100)}),
    "cooker": ("Cooker", "Kitchen", A, hob, {"width": (600, 450, 1200), "depth": (600, 450, 900), "height": (900, 700, 1100)}),
    "fridge": ("Fridge", "Kitchen", A, fridge, {"width": (600, 450, 1200), "depth": (650, 450, 900), "height": (1850, 800, 2200)}),
    "washing_machine": ("Washing machine", "Kitchen", A, washer, {"width": (600, 400, 800), "depth": (600, 400, 800), "height": (850, 700, 1100)}),
    "radiator": ("Radiator", "Services", "IfcSpaceHeater", radiator, {"width": (1000, 300, 3000), "height": (600, 200, 2000)}),
    "tree": ("Tree", "Outdoors", P, tree, {"width": (4000, 500, 20000), "height": (7000, 1000, 30000)}),
    "car": ("Car", "Outdoors", V, car, {"length": (4500, 3000, 7000), "width": (1800, 1400, 2500)}),
}
OLDER = {"IfcGeographicElement": "IfcBuildingElementProxy", "IfcVehicle": "IfcBuildingElementProxy"}


def parts(name: str, params: dict) -> list:
    _label, _group, _cls, make, spec = KIT[name]
    p = {k: max(lo, min(hi, float(params.get(k, dflt)))) for k, (dflt, lo, hi) in spec.items()}
    return make(p)


def rows() -> list:
    return [{"name": n, "label": v[0], "group": v[1], "ifc_class": v[2], "starter": True, "params": [{"name": k, "default": d, "min": lo, "max": hi} for k, (d, lo, hi) in v[4].items()]} for n, v in KIT.items()]


def ifc_class(name: str) -> str:
    cls = KIT[name][2]
    return OLDER.get(cls, cls)
