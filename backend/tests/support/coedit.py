LAYERS = ("Walls", "Doors", "Grid", "Notes")


class Editor:
    def __init__(self, doc, rng, part: bool = False):
        self.doc, self.rng, self.part = doc, rng, part
        self.count = 0
        self.errors: dict = {}

    def point(self):
        return [round(self.rng.uniform(0, 400), 3), round(self.rng.uniform(0, 300), 3)]

    def pick(self, n=1, kinds=None):
        d = self.doc.drawing
        pool = [h for h in d.spaces["model"] if h in d.ents and (kinds is None or d.ents[h].kind in kinds)]
        return self.rng.sample(pool, min(n, len(pool)))

    def command(self, name, /, **args):
        state = self.doc.get_runner().run_command(name, args)
        if state.get("error"):
            key = "%s: %s" % (name, state["error"][:70])
            self.errors[key] = self.errors.get(key, 0) + 1
        return state

    def typed(self, name, /, *inputs):
        return self.command(name, inputs=[str(x) for x in inputs])

    def step(self):
        self.count += 1
        name = self.rng.choices(*zip(*(PART if self.part else DRAWING)))[0]
        with self.doc.lock:
            getattr(self, name)()

    def line(self):
        self.command("line", points=[self.point() for _ in range(self.rng.randint(2, 4))])

    def circle(self):
        self.command("circle", center=self.point(), radius=round(self.rng.uniform(1, 40), 3))

    def poly(self):
        a, b = self.point(), self.point()
        self.typed("rectang", "%g,%g" % tuple(a), "%g,%g" % (b[0] + 1, b[1] + 1))

    def words(self):
        self.command("text", point=self.point(), height=2.5, text="note %d" % self.count)

    def dimension(self):
        a, b, c = self.point(), self.point(), self.point()
        self.typed("dimaligned", "%g,%g" % tuple(a), "%g,%g" % tuple(b), "%g,%g" % tuple(c))

    def move(self):
        self.command("move", handles=self.pick(self.rng.randint(1, 4)), delta=[round(self.rng.uniform(-30, 30), 2), round(self.rng.uniform(-30, 30), 2)])

    def copy(self):
        self.command("copy", handles=self.pick(self.rng.randint(1, 2)), delta=[round(self.rng.uniform(-30, 30), 2), 5.0])

    def rotate(self):
        self.command("rotate", handles=self.pick(2), base=self.point(), angle=self.rng.randint(1, 359))

    def erase(self):
        self.command("erase", handles=self.pick(self.rng.randint(1, 3)))

    def paint(self):
        self.command("chprop", handles=self.pick(2), color=self.rng.randint(1, 7))

    def relayer(self):
        self.command("chprop", handles=self.pick(2), layer=self.rng.choice(list(self.doc.drawing.tables["layers"].names())))

    def layer(self):
        self.command("layer", name=self.rng.choice(LAYERS), color=self.rng.randint(1, 7))

    def dropped_layer(self):
        self.command("laydel", names=[self.rng.choice(LAYERS)])

    def group(self):
        self.command("group", handles=self.pick(3))

    def ungroup(self):
        self.command("ungroup", handles=self.pick(1))

    def order(self):
        d = self.doc.drawing
        picked = self.pick(2)
        if picked:
            with self.doc.lock, self.doc.transaction("ORDER"):
                d._rec_space("model")
                rest = [h for h in d.spaces["model"] if h not in picked]
                d.spaces["model"] = picked + rest if self.rng.random() < 0.5 else rest + picked

    def block(self):
        name = "B%d%s" % (self.rng.randint(1, 5), self.doc.drawing.name_tag)
        self.command("block", name=name, base=self.point(), handles=self.pick(2), mode="convert")

    def insert(self):
        names = [n for n in self.doc.drawing.tables["blocks"].names() if not n.startswith("*")]
        if names:
            self.command("insert", name=self.rng.choice(names), point=self.point())

    def explode(self):
        self.command("explode", handles=self.pick(1, ("insert", "lwpolyline")))

    def hatch(self):
        self.command("hatch", handles=self.pick(1, ("circle", "lwpolyline")), pattern="ANSI31")

    def layout(self):
        self.command("layout", action="new", name="Sheet%d%s" % (self.rng.randint(1, 4), self.doc.drawing.name_tag))

    def undo(self):
        self._back(self.doc.do_undo)

    def redo(self):
        self._back(self.doc.do_redo)

    def _back(self, fn):
        from app.doc.document import CommandFailed

        try:
            with self.doc.lock:
                fn(self.rng.choice((1, 1, 1, 2)))
        except CommandFailed as err:
            key = "undo: " + str(err)[:60]
            self.errors[key] = self.errors.get(key, 0) + 1

    def _feature(self, label, fn):
        from app.doc.document import CommandFailed
        from app.param.store import ParamError
        from app.part.registry import PartError
        from app.solid.work import SolidError

        try:
            with self.doc.lock, self.doc.transaction(label):
                fn()
        except (PartError, ParamError, SolidError, CommandFailed, ValueError, KeyError) as err:
            key = "%s: %s" % (label, str(err)[:70])
            self.errors[key] = self.errors.get(key, 0) + 1

    def features(self, *types):
        from app.part import store

        return [r for r in store.ordered(self.doc.drawing) if not types or r["type"] in types]

    def block_feature(self):
        from app.doc.entities import LwPolyline
        from app.part import tree

        x, y = self.rng.randint(-40, 40), self.rng.randint(-40, 40)
        w, h = self.rng.randint(8, 30), self.rng.randint(8, 30)

        def run():
            d = self.doc.drawing
            poly = LwPolyline(vertices=[{"p": [float(a), float(b)], "bulge": 0.0} for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))], closed=True)
            handle = d.add_entity(poly, "model")
            first = not self.features("extrude")
            sk = tree.create_sketch(self.doc, plane="XY", entities=[handle])
            tree.add_feature(self.doc, "extrude" if first or self.rng.random() < 0.6 else "extrude_cut", {"depth1": self.rng.randint(4, 30)}, {"sketch": sk["id"]})

        self._feature("FEATURE", run)

    def edit_feature(self):
        from app.part import tree

        rows = self.features("extrude", "extrude_cut")
        if rows:
            self._feature("FEATUREEDIT", lambda: tree.edit_feature(self.doc, self.rng.choice(rows)["id"], params={"depth1": self.rng.randint(4, 40)}))

    def rename_feature(self):
        from app.part import tree

        rows = self.features()
        if rows:
            self._feature("FEATUREEDIT", lambda: tree.edit_feature(self.doc, self.rng.choice(rows)["id"], label="Part %d" % self.rng.randint(1, 9999)))

    def suppress(self):
        from app.part import tree

        rows = self.features("extrude", "extrude_cut")
        if rows:
            r = self.rng.choice(rows)
            self._feature("SUPPRESS", lambda: tree.set_suppressed(self.doc, r["id"], not r.get("suppressed")))

    def drop_feature(self):
        from app.part import tree

        rows = self.features()
        if len(rows) > 6:
            self._feature("FEATUREDELETE", lambda: tree.delete_feature(self.doc, self.rng.choice(rows)["id"], cascade=True, with_sketch=True))

    def reorder(self):
        from app.part import tree

        rows = self.features()
        if len(rows) > 2:
            a, b = self.rng.sample(rows, 2)
            self._feature("FEATUREMOVE", lambda: tree.reorder(self.doc, a["id"], b["id"]))


DRAWING = (("line", 16), ("circle", 9), ("poly", 5), ("words", 4), ("dimension", 2), ("move", 14), ("copy", 5), ("rotate", 4), ("erase", 9), ("paint", 6), ("relayer", 4), ("layer", 2), ("dropped_layer", 1),
           ("group", 2), ("ungroup", 1), ("order", 2), ("block", 1), ("insert", 2), ("explode", 1), ("hatch", 1), ("layout", 1), ("undo", 9), ("redo", 4))
PART = (("block_feature", 5), ("edit_feature", 8), ("rename_feature", 3), ("suppress", 3), ("drop_feature", 3), ("reorder", 3), ("line", 3), ("move", 2), ("undo", 5), ("redo", 2))
