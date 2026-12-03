"""The small linear algebra the exports compute, in one plain order that gives the same bytes on every computer.

numpy hands ``@``, ``np.dot``, ``np.linalg.norm`` and ``np.linalg.inv`` to BLAS and LAPACK, whose kernel the CPU
picks at import (OpenBLAS's for AVX-512 sums a dot product in another order than its kernel for AVX2, and either
fuses each multiply into its add, rounding once where a plain product and sum round twice), and its reductions
(``np.sum``, ``np.mean``, a norm along an axis) sum in blocks; so a GLB's keys moved in their last bits from one
computer to the next. Here every product is a multiply and every sum an add, element by element, in index order:
``a[0]*b[0] + a[1]*b[1] + a[2]*b[2]``, left to right, each rounded as IEEE 754 rounds it, never fused. numpy's
elementwise ``*``, ``+``, ``-``, ``/`` and ``sqrt`` round each value alone on every CPU, so these are exact functions
of their inputs, vectorised over any leading axes, and cad-occt's core computes the same (its ``mesh/glb.hpp``: the same
order, built with floating-point contraction off), so its GLB, STL and structure are the engine's byte for byte.
``acos`` is the C library's, as the core's: numpy's ``arccos`` is SVML's on a CPU with AVX-512, another last bit.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

__all__ = ["acos", "dot", "inverse", "matmul", "norm", "transform_points"]


def acos(x: Any) -> np.ndarray:
    """``arccos`` of each value (in [-1, 1]), the C library's (``math.acos``) on every CPU."""
    x = np.asarray(x, dtype=float)
    return np.fromiter(map(math.acos, x.ravel().tolist()), dtype=float, count=x.size).reshape(x.shape)


def dot(a: Any, b: Any) -> Any:
    """``a . b`` along the last axis, broadcast over the others: ``a[..., 0]*b[..., 0] + a[..., 1]*b[..., 1] + ...``
    in index order. Of two vectors, a numpy scalar (``float()`` it)."""
    a, b = np.asarray(a), np.asarray(b)
    found = a[..., 0] * b[..., 0]
    for k in range(1, a.shape[-1]):
        found = found + a[..., k] * b[..., k]
    return found


def norm(a: Any) -> Any:
    """The length along the last axis: ``sqrt(dot(a, a))``."""
    return np.sqrt(dot(a, a))


def matmul(a: Any, b: Any) -> np.ndarray:
    """``a @ b`` of (stacks of) matrices, ``(..., n, k) @ (..., k, m)``: each entry ``a[i, 0]*b[0, j] + ...`` in index
    order. A vector times a matrix is ``matmul(v[None], m)[0]``; a matrix times a vector, ``dot(m, v)``."""
    a, b = np.asarray(a), np.asarray(b)
    found = a[..., :, 0, None] * b[..., None, 0, :]
    for k in range(1, a.shape[-1]):
        found = found + a[..., :, k, None] * b[..., None, k, :]
    return found


def transform_points(points: Any, matrix: Any) -> np.ndarray:
    """Points (n x 3) placed by a 4x4: ``p[0]*R[r, 0] + p[1]*R[r, 1] + p[2]*R[r, 2] + t[r]`` per row ``r``, in the
    points' own precision (a mesh's float32, its matrix rounded to it first)."""
    points = np.asarray(points)
    matrix = np.asarray(matrix, dtype=float)
    rotation, offset = matrix[:3, :3].astype(points.dtype), matrix[:3, 3].astype(points.dtype)
    return np.stack([points[:, 0] * rotation[row, 0] + points[:, 1] * rotation[row, 1] + points[:, 2] * rotation[row, 2]
                     + offset[row] for row in range(3)], axis=1)


def inverse(matrix: Any) -> np.ndarray:
    """A 4x4's inverse: its LU with partial pivoting, each column's entries less their dot product with the ones
    above (left-looking: Crout), below the pivot scaled by its reciprocal; then the identity solved a column at a
    time, forward through L and back through U. Raises ``np.linalg.LinAlgError`` for a singular matrix."""
    m = np.asarray(matrix, dtype=float)
    a = [[float(m[r, c]) for c in range(4)] for r in range(4)]
    perm = [0, 0, 0, 0]
    for j in range(4):
        b = [a[i][j] for i in range(4)]
        for i in range(1, j):
            s = 0.0
            for k in range(i):
                s = s + a[i][k] * b[k]
            b[i] = b[i] - s
        for i in range(j, 4):
            s = 0.0
            for k in range(j):
                s = s + a[i][k] * b[k]
            b[i] = b[i] - s
        p = j
        for i in range(j + 1, 4):
            if abs(b[i]) > abs(b[p]):
                p = i
        perm[j] = p
        for i in range(4):
            a[i][j] = b[i]
        if p != j:
            a[j], a[p] = a[p], a[j]
        if a[j][j] == 0:
            raise np.linalg.LinAlgError("Singular matrix")
        if j < 3:
            r = 1.0 / a[j][j]
            for i in range(j + 1, 4):
                a[i][j] = a[i][j] * r
    x = [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]
    for j in range(4):
        if perm[j] != j:
            x[j], x[perm[j]] = x[perm[j]], x[j]
    for c in range(4):
        v = [x[i][c] for i in range(4)]
        for j in range(4):
            for i in range(j + 1, 4):
                v[i] = v[i] - a[i][j] * v[j]
        for j in range(3, -1, -1):
            v[j] = v[j] * (1.0 / a[j][j])
            for i in range(j):
                v[i] = v[i] - a[i][j] * v[j]
        for i in range(4):
            x[i][c] = v[i]
    return np.array(x)
