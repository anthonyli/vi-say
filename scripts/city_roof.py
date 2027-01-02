# SPDX-License-Identifier: Apache-2.0
"""Closed hip roof shell and separate mouldings in metres, +Y up."""

from math import ceil, dist, hypot, isfinite

from city_architecture import HipRoof
from city_geometry import Mesh

EAVE_THICKNESS = .16
RIDGE_HEIGHT = .18


def _slope(roof, side, divisions, steps, surface, fascia):
    # Integer fractions make the opposite sides meet at identical coordinates
    # even when traversing the ridge in reverse.
    across = [i / divisions for i in range(-divisions, divisions + 1)]
    eave = row = [roof.point(side, s, 0) for s in across]
    for j in range(1, steps + 1):
        upper = [roof.point(side, s, j / steps) for s in across]
        for i, (a, b) in enumerate(zip(row, row[1:])):
            c, d = upper[i + 1], upper[i]
            if c == d:  # Triangular end slope or a square roof's apex.
                surface.face(a, b, c)
            else:
                surface.face(a, b, c, d)
        row = upper

    # Return the lifted eave to a level soffit just inside the perimeter.
    base = roof.eave - EAVE_THICKNESS
    centre = (0, base, 0)
    lower = [(x, y - EAVE_THICKNESS, z) for x, y, z in eave]
    inset = min(.25, .48 / roof.run)
    inner = [(x, base, z) for x, _, z in (roof.point(side, s, inset) for s in across)]
    for i, (a, b) in enumerate(zip(eave, eave[1:])):
        fascia.face(a, lower[i], lower[i + 1], b)
        fascia.face(lower[i], inner[i], inner[i + 1], lower[i + 1])
        fascia.face(inner[i], centre, inner[i + 1])


def _roll(mesh, points, radius, height, *, under_cap=True):
    """Sweep a round-topped tile along a path straight in plan, curved in elevation."""
    dx, dz = points[-1][0] - points[0][0], points[-1][2] - points[0][2]
    scale = radius / hypot(dx, dz)
    # Opposing runs terminate under the ridge. Leave room for its cap so
    # they don't contribute coincident end faces on the same plane.
    if under_cap:
        a, b = points[-2:]
        t = min(.5, radius * .5 / dist(a, b))
        points[-1] = tuple(v + (u - v) * t for u, v in zip(a, b))
    # Shared transverse rings keep the curved run continuous. Sink its base
    # into the roof and cap only the two exposed ends.
    profile = [(1, -.5), (1, .32), (.72, .8), (0, 1), (-.72, .8), (-1, .32), (-1, -.5)]
    rings = [[(x + u * dz * scale, y + v * height, z - u * dx * scale)
              for u, v in profile] for x, y, z in points]
    for a, b in zip(rings, rings[1:]):
        for i in range(len(a)):
            mesh.face(a[i - 1], a[i], b[i], b[i - 1])
    for cap in (rings[0][::-1], rings[-1]):
        for i in range(1, len(cap) - 1):
            mesh.face(cap[0], cap[i], cap[i + 1])


def roof_meshes(roof: HipRoof, tile_spacing=.24, *, detail=True) -> dict[str, Mesh]:
    """Return material groups. Coarse roofs omit individual tile rolls."""
    if type(tile_spacing) not in (float, int) or not isfinite(tile_spacing) or tile_spacing <= 0:
        raise ValueError("瓦垄间距须为有限正数")
    if detail and max(roof.width, roof.depth) / tile_spacing > 512:
        raise ValueError("单面瓦垄超过 512 道，请增大间距或关闭细节")
    groups = {name: Mesh() for name in ("Roof", "Fascia", "Ridges")}
    if detail:
        groups["Tiles"] = Mesh()
    steps = 12 if detail else 6
    ridges = groups["Ridges"]
    for side in range(4):
        half = roof.half_span(side)
        divisions = max(4, ceil(half / tile_spacing)) if detail else 5
        _slope(roof, side, divisions, steps, groups["Roof"], groups["Fascia"])
        hip = [roof.point(side, 1, j / steps) for j in range(steps + 1)]
        _roll(ridges, hip, .085, .12)
        if detail:
            count = max(1, round(2 * half / tile_spacing))
            pitch = 2 * half / count
            radius = min(.048, .2 * pitch)
            for i in range(count):
                along = (i + .5) * pitch - half
                length = min(roof.run, half - abs(along))
                runs = max(1, ceil(steps * length / roof.run))
                _roll(groups["Tiles"], roof.tile_run(side, along, runs), radius, radius)

    if roof.width == roof.depth:
        y = roof.eave + roof.rise
        ridges.tube((0, y, 0), (0, y + RIDGE_HEIGHT, 0), .11, sides=12)
    else:
        side = 0 if roof.width > roof.depth else 1
        _roll(ridges, [roof.point(side, s, 1) for s in (-1, 1)], .11, RIDGE_HEIGHT,
              under_cap=False)
    return groups
