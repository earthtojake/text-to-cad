"""A structure held to another but for the placements a file holds in their canonical form: a document's file holds
each placement's rotation re-made from a value on a grid 2^-40 wide (packages/libcad/README.md, "The canonical form"),
the build's tree in memory the rotation its code made, so a matrix made of one and of the other differ in their last
dozen bits, and a point they place by that much of its distance."""

from __future__ import annotations

import math
from typing import Any

# How far a number of a placement in its canonical form may lie from the build's: a part of 10^9 of the number, or of
# one millimetre for a smaller one.
REACH = 1e-9


def differences(got: Any, want: Any, at: str = "") -> list[str]:
    """Where ``got`` differs from ``want``: in its shape, its keys, any value but a number, or a number by more than
    ``REACH`` of it."""
    if isinstance(want, dict):
        if not isinstance(got, dict) or list(got) != list(want):
            return [f"{at}: keys {list(got) if isinstance(got, dict) else got!r} != {list(want)}"]
        return [found for key in want for found in differences(got[key], want[key], f"{at}/{key}")]
    if isinstance(want, (list, tuple)):
        if not isinstance(got, (list, tuple)) or len(got) != len(want):
            return [f"{at}: {got!r} != {want!r}"]
        return [found for n, (a, b) in enumerate(zip(got, want)) for found in differences(a, b, f"{at}[{n}]")]
    if isinstance(want, float) and isinstance(got, (int, float)) and not isinstance(got, bool):
        return [] if math.isclose(got, want, rel_tol=REACH, abs_tol=REACH) else [f"{at}: {got!r} != {want!r}"]
    return [] if got == want else [f"{at}: {got!r} != {want!r}"]
