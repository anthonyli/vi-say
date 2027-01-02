# SPDX-License-Identifier: Apache-2.0
"""Setback towers with a shared bay grid for street glazing and close-up framing."""
from dataclasses import dataclass, field

from city_geometry import Mesh, _number
from city_kit import material_png


@dataclass(frozen=True)
class Tower:
    tiers: list = field(default_factory=lambda: [
        dict(width=34, depth=26, storeys=18, floor_height=4),
        dict(width=29, depth=21, storeys=6, floor_height=3.8),
        dict(width=23, depth=16, storeys=2, floor_height=4.6),
    ])
    bay: float = 2.8

    def __post_init__(self):
        if not isinstance(self.tiers, list) or not 1 <= len(self.tiers) <= 8:
            raise ValueError('塔楼从下往上填写 1 至 8 段 tiers')
        if not _number(self.bay) or not 1.5 <= self.bay <= 6:
            raise ValueError('幕墙分格 bay 为 1.5 至 6 米')
        w = d = 120
        floors = height = 0
        for tier in self.tiers:
            if not isinstance(tier, dict) or set(tier) != {'width', 'depth', 'storeys', 'floor_height'}:
                raise ValueError('每段填写 width、depth、storeys 和 floor_height')
            width, depth, count, step = (tier[k] for k in ('width', 'depth', 'storeys', 'floor_height'))
            if (not all(map(_number, (width, depth, step))) or not 6 <= width <= w
                    or not 6 <= depth <= d or not 2.5 <= step <= 8):
                raise ValueError('每段宽深为 6 至 120 米且逐段不增加，层高为 2.5 至 8 米')
            if type(count) is not int or not 1 <= count <= 180 - floors:
                raise ValueError('每段层数为正整数，全楼不超过 180 层')
            w, d = width, depth
            floors += count
            height += count * step
        if height > 1000:
            raise ValueError('总高不能超过 1000 米')


COLORS = {'Glass': '#c3e2ef', 'Decks': '#a5afb2', 'Mullions': '#b8c4c6',
          'Transoms': '#516577', 'Crown': '#d8d0bd'}
FINISHES = {'Glass': (.20, .35), 'Mullions': (.36, .58),
            'Transoms': (.44, .46), 'Crown': (.35, .49)}


def _bays(span, spec):
    return max(2, round((span - .4) / spec.bay))


def tower_meshes(spec, *, detail=True):
    """Glazing is recessed 20 cm behind each terrace edge. Y is up."""
    parts = {name: Mesh() for name in COLORS}
    y = 0
    for i, tier in enumerate(spec.tiers):
        width, depth = tier['width'], tier['depth']
        step, floors = tier['floor_height'], tier['storeys']
        top = y + floors * step
        if i == 0:
            parts['Decks'].box((0, .15, 0), (width, .3, depth))
        last = i == len(spec.tiers)-1
        if not last:
            parts['Decks'].box((0, top-.18, 0), (width, .36, depth))
        elif detail:
            # The two recessed strips replace solid sections of the crown.
            for lo, hi, inset in ((0, .19, 0), (.19, .28, .08), (.28, .44, 0),
                                  (.44, .53, .08), (.53, .72, 0)):
                key = 'Transoms' if inset else 'Crown'
                parts[key].box((0, top-(lo+hi)/2, 0), (width-inset, hi-lo, depth-inset))
        else:
            parts['Crown'].box((0, top-.36, 0), (width, .72, depth))
        for x in (-1, 1):
            for z in (-1, 1):
                center = (x*(width/2-.14), (y+top)/2, z*(depth/2-.14))
                parts['Mullions'].box(center, (.24, top-y, .24))
        for side, (u, v) in enumerate(((1, 0), (0, -1), (-1, 0), (0, 1))):
            # Local +X follows the facade. Local +Z points outward.
            span, reach = (depth, width) if side % 2 else (width, depth)
            half, out = span/2-.2, reach/2-.2
            cols = _bays(span, spec)

            def point(x, h, z):
                return (u*x - v*z, h, v*x + u*z)

            def bar(material, x, h, z, w, tall, projection):
                size = (w, tall, projection) if u else (projection, tall, w)
                parts[material].box(point(x, h, z), size)

            parts['Glass'].face(point(-half, y, out), point(half, y, out),
                                point(half, top, out), point(-half, top, out))
            if detail:
                for column in range(1, cols):
                    x = half * (2*column/cols - 1)
                    bar('Mullions', x, (y+top)/2, out+.08, .12, top-y, .2)
                for level in range(1, floors):
                    bar('Transoms', 0, y+level*step, out+.03, 2*half, .18, .10)
        y = top
    return {k: v for k, v in parts.items() if v.positions}


def tower_textures(parts, spec, detail):
    """One atlas. Window shades stay put when the player switches model detail."""
    import numpy as np

    base = spec.tiers[0]
    cols = 2*(_bays(base['width'], spec) + _bays(base['depth'], spec))
    rows = sum(t['storeys'] for t in spec.tiers)
    n = 12 if detail else 6
    image = np.full((rows*n, cols*n, 3), [81, 104, 116], dtype=np.uint8)
    rng = np.random.default_rng(42)
    uv = []
    row = rows
    for tier in spec.tiers:
        bottom = row
        row -= tier['storeys']
        start = 0
        for side, span in enumerate((tier['width'], tier['depth'])*2):
            end = start + _bays(span, spec)
            a, b = start/cols, end/cols
            low, high = bottom/rows, row/rows
            uv.extend([(a, low), (b, low), (b, high), (a, low), (b, high), (a, high)])
            # The glass picks up more of the sky upstairs. Keep one darker
            # spandrel per storey and vary the blinds from office to office.
            for j in range(row, bottom):
                sky = 65*(1-j/rows) + (12, -5, -13, 4)[side]
                for k in range(start, end):
                    y, x = j*n, k*n
                    value = sky + rng.integers(-26, 27)
                    cell = image[y:y+n, x:x+n]
                    cell[n//6:2*n//3, n//6:] = [85+value, 123+value, 147+value]
                    cell[5*n//6:, :] = [126, 143, 152]
                    cell[:, :n//6] = [152, 166, 172]
            start = end
    return {'Glass': (uv, material_png(image))}
