# SPDX-License-Identifier: Apache-2.0
"""A closed board with an integral print face, in metres. Local +X reads to the right."""

from dataclasses import dataclass

from city_geometry import Mesh, _number


@dataclass(frozen=True)
class Panel:
    width: float = .2
    height: float = .26
    thickness: float = .012
    upright: bool = False


COLORS = {'Print': '#ffffff', 'Edges': '#dbccad', 'Back': '#653f30'}

# The same winding and diagonal as Mesh.face, starting at the image's top left.
PRINT_UV = ((0, 0), (0, 1), (1, 1), (0, 0), (1, 1), (1, 0))


def panel_meshes(panel, *, detail=True):
    """The rim and the artwork share corners. There is no solid lid below the art."""
    w, h, t = panel.width, panel.height, panel.thickness
    if not all(_number(x) and x > 0 for x in (w, h, t)) or type(panel.upright) is not bool:
        raise ValueError('印刷板宽、高、厚度须为正数，upright 使用布尔值')

    def ring(level, inset):
        # Flat on the desk (+Y), or standing on its bottom edge (+Z).
        def point(x, z):
            return (x, h/2-z, level-t/2) if panel.upright else (x, level, z)
        x, z = w/2-inset, h/2-inset
        return (point(-x, -z), point(-x, z), point(x, z), point(x, -z))

    if detail:
        bevel = min(t/8, w/100, h/100)
        rings = [ring(0, bevel), ring(bevel, 0), ring(t-bevel, 0), ring(t, bevel)]
    else:
        rings = [ring(0, 0), ring(t, 0)]
    edges = Mesh()
    for lower, upper in zip(rings, rings[1:]):
        for j in range(4):
            edges.face(lower[j-1], lower[j], upper[j], upper[j-1])
    return {'Print': Mesh().face(*rings[-1]), 'Edges': edges,
            'Back': Mesh().face(*reversed(rings[0]))}
