class Spaces(dict):
    def __init__(self, *given):
        super().__init__(*given)
        self._gone = {}

    def settle(self, name) -> None:
        gone = self._gone.pop(name, None)
        if gone:
            lst = dict.get(self, name)
            if lst is not None:
                lst[:] = [h for h in lst if h not in gone]

    def settle_all(self) -> None:
        for name in list(self._gone):
            self.settle(name)

    def discard(self, name, handle) -> None:
        if dict.__contains__(self, name):
            gone = self._gone.get(name)
            if gone is None:
                gone = self._gone[name] = set()
            gone.add(handle)

    def append(self, name, handle) -> None:
        gone = self._gone
        if name in gone and handle in gone[name]:
            self.settle(name)
        lst = dict.get(self, name)
        if lst is None:
            lst = []
            dict.__setitem__(self, name, lst)
        lst.append(handle)

    def __getitem__(self, name):
        if self._gone:
            self.settle(name)
        return dict.__getitem__(self, name)

    def __setitem__(self, name, handles) -> None:
        self._gone.pop(name, None)
        dict.__setitem__(self, name, handles)

    def __delitem__(self, name) -> None:
        self._gone.pop(name, None)
        dict.__delitem__(self, name)

    def __iter__(self):
        return dict.__iter__(self)

    def __eq__(self, other):
        self.settle_all()
        if isinstance(other, Spaces):
            other.settle_all()
        return dict.__eq__(self, other)

    __hash__ = None

    def get(self, name, default=None):
        if self._gone:
            self.settle(name)
        return dict.get(self, name, default)

    def setdefault(self, name, default=None):
        if self._gone:
            self.settle(name)
        return dict.setdefault(self, name, default)

    def pop(self, name, *default):
        self.settle(name)
        return dict.pop(self, name, *default)

    def items(self):
        self.settle_all()
        return dict.items(self)

    def values(self):
        self.settle_all()
        return dict.values(self)

    def copy(self):
        return Spaces(self.items())

    def __reduce__(self):
        return Spaces, (dict(self.items()),)
