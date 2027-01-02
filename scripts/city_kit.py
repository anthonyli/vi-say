# SPDX-License-Identifier: Apache-2.0
"""Shared operations for turned forms and materials in the city model library."""
import io
from math import cos, hypot, sin, tau

from city_geometry import Mesh


def ring(radius, y, sides, shift=0):
    """Positive angles turn from +Z toward +X, around the vertical axis."""
    if not radius:
        return [(0, y, 0)] * sides
    return [(radius*sin(shift+tau*i/sides), y, radius*cos(shift+tau*i/sides))
            for i in range(sides)]


def lathe(profile, sides, *, shift=0, smooth=False):
    """Revolve a (radius, height) section from the lower axis toward the upper axis.

    For turned ceramics share the profile tangent across a strip boundary. Keep
    mouldings and cut stone sharp. At the axis use one triangle per sector.
    """
    mesh = Mesh()
    rings = [ring(r, y, sides, shift) for r, y in profile]
    normals = []
    if smooth:
        for i, (r, y) in enumerate(profile):
            a, b = profile[max(0, i-1)], profile[min(i+1, len(profile)-1)]
            dr, dy = b[0]-a[0], b[1]-a[1] if r else 0
            length = hypot(dr, dy)
            normals.append(ring(dy/length, -dr/length, sides, shift))
    for i, (bottom, top) in enumerate(zip(rings, rings[1:])):
        for j in range(sides):
            a, b, c, d = bottom[j-1], bottom[j], top[j], top[j-1]
            if a != b:
                mesh.face(a, b, c)
                if smooth:
                    mesh.normals[-3:] = normals[i][j-1], normals[i][j], normals[i+1][j]
            if c != d:
                mesh.face(a, c, d)
                if smooth:
                    mesh.normals[-3:] = normals[i][j-1], normals[i+1][j], normals[i+1][j-1]
    return mesh


def material_png(rgb):
    """Encode procedurally sampled material colours directly into the GLB."""
    import numpy as np
    from PIL import Image

    pixels = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    with io.BytesIO() as f:
        Image.fromarray(pixels).save(f, format='PNG')
        return f.getvalue()
