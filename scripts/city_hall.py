# SPDX-License-Identifier: Apache-2.0
"""A single-storey timber hall. X across the front, Y up, entrance facing +Z."""

from dataclasses import dataclass
from math import isfinite

from city_architecture import HipRoof
from city_geometry import Mesh
from city_roof import EAVE_THICKNESS, roof_meshes


@dataclass(frozen=True)
class Hall:
    """Width and depth are measured at the eaves. Column centres are inset by overhang."""

    width: float
    depth: float
    eave: float
    rise: float
    bays: int = 3
    side_bays: int = 2
    overhang: float = .9
    lift: float = .32
    curvature: float = .54
    tile_spacing: float = .24

    def roof(self):
        roof = HipRoof(self.width, self.depth, self.eave, self.rise, self.lift, self.curvature)
        if type(self.overhang) not in (float, int) or not isfinite(self.overhang) or self.overhang < .5:
            raise ValueError('出檐从柱心量，至少留出 0.5 米容纳檐下构件')
        if not all(type(x) is int and 1 <= x <= 49 for x in (self.bays, self.side_bays)) or not self.bays % 2:
            raise ValueError('开间数为 1 至 49 的整数，正面用奇数开间把入口放在中央')
        if self.eave < 3 or min((self.width - 2*self.overhang) / self.bays,
                                (self.depth - 2*self.overhang) / self.side_bays) < 1.2:
            raise ValueError('本构件檐高至少 3 米，前后及两侧柱距至少 1.2 米')
        return roof


# Pale stone, dark timbers and a blue-green tiled roof. A project can override each finish.
COLORS = {
    'Plinth': '#b6aba0', 'Stone': '#dbd1ba', 'Plaster': '#f2e4c9',
    'Columns': '#943a26', 'Beams': '#632d20', 'Brackets': '#366864',
    'Trim': '#cf9f52', 'Windows': '#8eada7', 'Lattice': '#48241c',
    'Doors': '#85392a', 'Roof': '#314751', 'Tiles': '#526b73',
    'Fascia': '#532e22', 'Ridges': '#80938c',
}


def _facade(parts, side, span, offset, count, ceiling, detail):
    """Distribute the same bay grid on all four sides without duplicating corner posts."""
    sign = 1 if side < 2 else -1
    pitch = span / count
    floor = .48
    height = ceiling - floor

    def point(u, y, v):
        z = offset + v
        return (sign*z, y, -sign*u) if side % 2 else (sign*u, y, sign*z)

    def box(key, u, y, v, w, h, d):
        size = (d, h, w) if side % 2 else (w, h, d)
        parts[key].box(point(u, y, v), size)

    # Each side owns its first corner. Continuous lintels meet above the columns.
    box('Beams', 0, ceiling - .135, 0, span, .27, .26)
    box('Trim', 0, ceiling - .20, .135, span, .035, .018)
    for i in range(count):
        x = -span / 2 + i*pitch
        parts['Columns'].tube(point(x, floor, 0), point(x, ceiling-.26, 0), .125, 12 if detail else 6)
        box('Stone', x, floor + .09, 0, .38, .18, .38)
        box('Brackets', x, ceiling - .34, 0, .54, .16, .46)
        if detail:
            box('Beams', x, ceiling - .45, 0, .38, .11, .38)
            box('Trim', x, ceiling - .28, .04, .63, .055, .5)
            box('Brackets', x, ceiling - .13, .10, .21, .21, .7)
            parts['Trim'].tube(point(x, floor+.18, 0), point(x, floor+.22, 0), .151, 12)

        # The infill sits behind the colonnade. Keep the centre entrance clear of window rails.
        u = x + pitch/2
        door = side == 0 and i == count//2
        w = min(pitch*.76, 2.9 if door else 4)
        bottom = floor if door else floor + height*.22
        top = floor + height*.79
        mid = (top + bottom) / 2
        h = top - bottom
        box('Lattice', u, mid, -.31, w+.12, h+.14, .13)
        box('Doors' if door else 'Windows', u, mid, -.235, w, h, .045)
        if door:
            box('Lattice', u, mid, -.195, .04, h, .045)
            if detail:
                for direction in (-1, 1):
                    box('Trim', u+direction*.09, mid, -.148, .055, .25, .06)
                    box('Beams', u+direction*w*.25, mid+.09*h, -.205, .4*w, h*.66, .042)
        else:
            panes = 6 if detail else 2
            for j in range(1, panes):
                box('Lattice', u+w*(j/panes-.5), mid, -.193, .036, h, .045)
            for fraction in ((.24, .68, .8) if detail else (.68,)):
                box('Lattice', u, bottom+h*fraction, -.17, w+.04, .045, .044)
            if detail:
                box('Stone', u, bottom-.08, -.23, w+.22, .083, .22)


def hall_meshes(spec: Hall, *, detail=True):
    """Keep the footprint, eave datum, ridge and doorway identical for both distances."""
    roof = spec.roof()
    parts = roof_meshes(roof, spec.tile_spacing, detail=detail)
    parts.update({key: Mesh() for key in COLORS if key not in ('Roof', 'Tiles', 'Fascia', 'Ridges')})
    width = spec.width - 2*spec.overhang
    depth = spec.depth - 2*spec.overhang
    ceiling = spec.eave - EAVE_THICKNESS
    parts['Plinth'].box((0, .19, 0), (width+.72, .38, depth+.72))
    parts['Stone'].box((0, .43, 0), (width+.82, .10, depth+.82))
    for i in range(3):
        parts['Plinth'].box((0, .08*(i+1), depth/2+.41+.34*(2.5-i)),
                            (min(3.4, width/spec.bays+.18), .16*(i+1), .34))
    parts['Plaster'].box((0, (.48+ceiling)/2, 0), (width-.68, ceiling-.48, depth-.68))
    for side in range(4):
        if side % 2:
            _facade(parts, side, depth, width/2, spec.side_bays, ceiling, detail)
        else:
            _facade(parts, side, width, depth/2, spec.bays, ceiling, detail)
    return parts
