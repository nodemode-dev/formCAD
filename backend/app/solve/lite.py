"""The few sparse matrix steps of the solver on plain NumPy arrays, for devices where SciPy has no build."""

import numpy as np


class Matrix:
    __array_ufunc__ = None

    def __init__(self, a) -> None:
        self.a = np.asarray(a, dtype=float)
        self.shape = self.a.shape

    @property
    def T(self):
        return Matrix(self.a.T)

    def tocsr(self):
        return self

    def tocsc(self):
        return self

    def toarray(self):
        return self.a.copy()

    def eliminate_zeros(self) -> None:
        return None

    def multiply(self, other):
        return Matrix(self.a * other.a)

    def sum(self, axis=None):
        return self.a.sum(axis=axis, keepdims=axis is not None)

    def __getitem__(self, rows):
        return Matrix(np.atleast_2d(self.a[rows]))

    def __matmul__(self, other):
        return Matrix(self.a @ other.a) if isinstance(other, Matrix) else self.a @ other

    def __add__(self, other):
        return Matrix(self.a + other.a)

    def __mul__(self, k):
        return Matrix(self.a * k)

    __rmul__ = __mul__

    @property
    def indptr(self):
        return np.concatenate([[0], np.cumsum(np.count_nonzero(self.a, axis=1))])

    @property
    def indices(self):
        return np.nonzero(self.a)[1]

    @property
    def data(self):
        return self.a[np.nonzero(self.a)]


def csr_matrix(entries, shape):
    values, (rows, cols) = entries
    a = np.zeros(shape)
    np.add.at(a, (np.asarray(rows, dtype=np.int64), np.asarray(cols, dtype=np.int64)), values)
    return Matrix(a)


def diags(values):
    return Matrix(np.diag(np.asarray(values, dtype=float)))


def identity(n, format=None):
    return Matrix(np.eye(n))


class Factor:
    def __init__(self, a) -> None:
        self.a = a

    def solve(self, b):
        try:
            return np.linalg.solve(self.a, b)
        except np.linalg.LinAlgError as err:
            raise RuntimeError("Factor is exactly singular") from err


def splu(a, **_kw):
    if np.linalg.matrix_rank(a.a) < a.shape[0]:
        raise RuntimeError("Factor is exactly singular")
    return Factor(a.a)


def lsqr(a, b, **_kw):
    return (np.linalg.lstsq(a.a, b, rcond=None)[0],)


def install() -> None:
    import sys

    from app.solve import batch, numeric

    here = sys.modules[__name__]
    batch.sp = numeric.sp = numeric.spl = here
