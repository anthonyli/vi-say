# SPDX-License-Identifier: Apache-2.0
"""Double-ended vehicle ferry. +X is forward, +Y is up, the waterline is Y=0."""
from dataclasses import dataclass
from math import ceil, cos, sin, tau

from city_geometry import Mesh, _number


@dataclass(frozen=True)
class Ferry:
    length: float = 24
    width: float = 8
    deck_height: float = 1.4
    taper: float = .12
    rail_height: float = 1.05
    cabin_length: float = 4
    cabin_side: int = 1
    fenders: int = 6

    def __post_init__(self):
        if (not all(map(_number, (self.length, self.width, self.deck_height, self.taper,
                                  self.rail_height, self.cabin_length)))
                or not 12 <= self.length <= 60 or not 4 <= self.width <= 18
                or not 2*self.width <= self.length <= 6*self.width
                or not .55 <= self.deck_height <= 3 or not .04 <= self.taper <= .28
                or not .75 <= self.rail_height <= 1.4 or not 2 <= self.cabin_length <= .5*self.length):
            raise ValueError('船长 12 至 60 米，船宽 4 至 18 米，长宽比 2 至 6。检查甲板高、收分、栏高和驾驶室长度')
        if (type(self.cabin_side) is not int or self.cabin_side not in (-1, 1)
                or type(self.fenders) is not int or not 0 <= self.fenders <= 16):
            raise ValueError('驾驶室侧向填 1 或 -1，单侧护舷数为 0 至 16 的整数')


COLORS = {'Hull': '#1e5361', 'Boot': '#943d2b', 'Deck': '#967e65', 'House': '#f6f2e1',
          'Windows': '#305366', 'Rails': '#d4dadb', 'Safety': '#eab640', 'Rubber': '#24272b'}


def _hull(parts, spec):
    """Share each chine between adjacent strakes and close only the outer skin."""
    length, width, height = spec.length, spec.width, spec.deck_height

    def ring(level, shrink):
        cut = .08*width
        x = length/2 - shrink*spec.taper*width
        z = width/2 * (1-shrink*spec.taper)
        return [(u, level*height, v) for u, v in
                ((x,z-cut), (x,cut-z), (x-cut,-z), (cut-x,-z),
                 (-x,cut-z), (-x,z-cut), (cut-x,z), (x-cut,z))]

    lower = ring(0, 1)
    for j in range(8):
        parts['Boot'].face((0, 0, 0), lower[j], lower[j-1])
    for key, level, shrink in (('Boot', .16, .7), ('Hull', .83, .09),
                               ('House', .91, .04), ('Hull', 1, 0)):
        upper = ring(level, shrink)
        for j in range(8):
            parts[key].face(lower[j-1], lower[j], upper[j], upper[j-1])
        lower = upper
    for j in range(8):
        parts['Deck'].face((0, height, 0), lower[j-1], lower[j])


def _fender(mesh, x, y, z, radius, detail):
    """Tyre around the local Z axis, without caps or duplicated end faces."""
    n, m = (20, 8) if detail else (10, 4)
    rings = []
    for i in range(n):
        a = tau*i/n
        row = []
        for j in range(m):
            b = tau*j/m
            r = radius*(1 + .32*cos(b))
            row.append((x+r*cos(a), y+r*sin(a), z+.32*radius*sin(b)))
        rings.append(row)
    for i in range(n):
        for j in range(m):
            mesh.face(rings[i-1][j-1], rings[i][j-1], rings[i][j], rings[i-1][j])


def _cabin(parts, spec, detail):
    x, y, z = -.1*spec.length, spec.deck_height, spec.cabin_side*.33*spec.width
    w, d = spec.cabin_length, min(.21*spec.width, 3.2)
    house = parts['House']
    house.box((x, y+.96, z), (w, 1.92, d))
    parts['Hull'].box((x, y+1.97, z), (w+.14, .1, d+.14))
    parts['Windows'].box((x, y+2.56, z), (w, 1.08, d))
    house.box((x, y+3.19, z), (w+.26, .18, d+.26))
    mast = (x, y+4.54, z)
    parts['Rails'].tube((x, y+3.26, z), mast, .046, 10 if detail else 5)
    parts['Safety'].tube(mast, (x, y+4.7, z), .10, 12 if detail else 6)
    if detail:
        for side in (-1, 1):
            for axis, span in ((0, w), (2, d)):
                count = ceil(span/.95)
                for i in (range(count+1) if axis == 0 else range(1, count)):
                    u = (i/count-.5)*span
                    dx, dz = (u, side*(d/2+.02)) if axis == 0 else (side*(w/2+.02), u)
                    house.box((x+dx, y+2.56, z+dz), (.07, 1.1, .07))
            for i in range(4):
                parts['Windows'].box((x+w*(i-1.5)/4, y+1.29, z+side*d/2), (.18*w, .66, .06))


def ferry_meshes(spec, *, detail=True):
    parts = {key: Mesh() for key in COLORS}
    _hull(parts, spec)
    _cabin(parts, spec, detail)
    l, w, h = spec.length, spec.width, spec.deck_height
    rails, safety = parts['Rails'], parts['Safety']
    for s in (-1, 1):
        z = s*.46*w
        # Raised loading ramp at each end. Rotate the plate about its hinge.
        angle = s*.64
        ramp = Mesh().box((0, .04, 0), (.075*l, .08, .38*w))
        def tilt(x, y, z):
            return x*cos(angle)-y*sin(angle), x*sin(angle)+y*cos(angle), z
        for p, normal in zip(ramp.positions, ramp.normals):
            u, v, t = tilt(*p)
            parts['Hull'].positions.append((s*.45*l+u, h+.0375*l*sin(.64)+v, t))
            parts['Hull'].normals.append(tilt(*normal))
        safety.box((0, h+.008, .19*w*s), (.82*l, .016, .075))
        parts['Hull'].box((0, h+.065, z), (.83*l, .13, .10))
        safety.box((0, h+spec.rail_height, z), (.82*l, .064, .06))
        posts = ceil(.82*l/(1.25 if detail else 3.5))
        for i in range(posts+1):
            rails.box((.82*l*(i/posts-.5), h+spec.rail_height/2, z), (.05, spec.rail_height, .05))
        if detail:
            for level in (.38, .69):
                rails.box((0, h+spec.rail_height*level, z), (.82*l, .04, .045))
            for end in (-1, 1):
                x = end*.42*l
                rails.tube((x, h, s*.32*w), (x, h+.41, s*.32*w), .085)
                safety.tube((x, h+.4, s*.32*w), (x, h+.47, s*.32*w), .13)
        for j in range(spec.fenders):
            pitch = .8*l/spec.fenders
            x = (j-(spec.fenders-1)/2)*pitch
            radius = min(.24*h, .36, .3*pitch)
            face = s*(.5*w+.22*radius)
            _fender(parts['Rubber'], x, h*.59, face, radius, detail)
            for sign in ((-1, 1) if detail else (0,)):
                dx = sign*.45*radius
                rails.tube((x+dx, h+.06, z), (x+dx, h*.59+.9*radius, face), .018, 5)
    return {k: m for k, m in parts.items() if m.positions}
