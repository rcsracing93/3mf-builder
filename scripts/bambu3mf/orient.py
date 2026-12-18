"""Orientation (2.0.0-alpha.3): the object key rotate = [x, y, z], in degrees, X first, then Y, then Z, about the fixed plate axes.
The builder turns the mesh (Mesh.turn); every transform in the file stays identity plus offset.
shortcut: one small module (parse, checks, hint, summary text, data loader); the mesh measures stay in mesh.py. Limit: none.
"""
import math


def parse_rotate(value, where, chk):
    """None (no key, or all three angles 0 after % 360) or a tuple of three floats in [0, 360). O1 on a bad value."""
    if value is None:
        return None
    if not (isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
            and all(math.isfinite(v) and -360 <= v <= 360 for v in value)):
        chk.err(where, "must be [x, y, z] in degrees, each from -360 to 360 (X first, then Y, then Z, about the plate axes)")
        return None
    rot = []
    for v in value:
        a = float(v) % 360.0
        rot.append(0.0 if a == 360.0 else a)            # -1e-20 % 360.0 is 360.0
    return tuple(rot) if any(rot) else None
