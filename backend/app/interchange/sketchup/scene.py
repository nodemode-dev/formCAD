"""What both forms of a SketchUp file are read into: parts with faces and lines, and their placements. Lengths are inches."""


class Face:
    __slots__ = ("rings", "material", "layer", "hidden")

    def __init__(self, rings, material, layer, hidden):
        self.rings = rings
        self.material = material
        self.layer = layer
        self.hidden = hidden


class Place:
    __slots__ = ("part", "matrix", "name", "material", "layer", "hidden")

    def __init__(self, part, matrix, name, material, layer, hidden):
        self.part = part
        self.matrix = matrix
        self.name = name
        self.material = material
        self.layer = layer
        self.hidden = hidden


class Part:
    def __init__(self, name: str):
        self.name = name
        self.points = []
        self.faces = []
        self.lines = []
        self.places = []
        self.texts = []


class Scene:
    def __init__(self):
        self.version = ""
        self.unit = 0
        self.parts = {}
        self.root = Part("Model")
        self.materials = {}
        self.layers = {}
        self.textures = 0
        self.pictures = {}
        self.other = {}
        self.cut = ""
