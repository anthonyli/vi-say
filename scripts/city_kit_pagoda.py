# SPDX-License-Identifier: Apache-2.0
"""Parametric masonry pagoda, +Z entrance. All distances in metres."""
from dataclasses import dataclass
from math import cos, isfinite, pi, sin, sqrt, tau

from city_geometry import Mesh
from city_kit import lathe, material_png


@dataclass(frozen=True)
class Pagoda:
    height: float = 38
    diameter: float = 14
    storeys: int = 5
    sides: int = 8
    taper: float = .72
    balustrade: bool = True

    def __post_init__(self):
        if (type(self.sides) is not int or self.sides not in (4, 6, 8, 10, 12) or
                type(self.storeys) is not int or not 1 <= self.storeys <= 13 or
                type(self.balustrade) is not bool):
            raise ValueError('塔身用 4 至 12 的偶数边、1 至 13 层，balustrade 为布尔值')
        if (not all(type(v) in (int, float) and isfinite(v) for v in
                    (self.height, self.diameter, self.taper)) or
                not 2 <= self.height <= 200 or not 1 <= self.diameter <= 100 or
                not .50 <= self.taper <= 1 or
                not .16 <= self.height/self.storeys/self.diameter <= 1.5):
            raise ValueError('塔高 2 至 200 米，基座外径 1 至 100 米，收分 0.5 至 1，检查层高比例')


COLORS = {
    'Plinth': '#9c9484', 'Masonry': '#d6c6ad', 'Carving': '#cfbfa5',
    'Pillars': '#b6a18a', 'Brackets': '#77675a', 'Shadow': '#423531',
    'Screens': '#301f18', 'Lattice': '#845236', 'Balusters': '#c8bca5',
    'Eaves': '#4d5961', 'Fascia': '#776757', 'Hips': '#898a83', 'Spire': '#bd8439',
}
FINISHES = {'Spire': (.34, .68), 'Lattice': (.56, 0), 'Eaves': (.65, 0)}


class _Bay:
    """Local façade coordinates, with X along one side and Z measured from the axis."""
    def __init__(self, angle):
        self.angle = angle
        self.s, self.c = sin(angle), cos(angle)

    def __call__(self, x, y, z):
        return (self.c*x + self.s*z, y, self.c*z - self.s*x)

    def block(self, mesh, centre, size):
        box = Mesh().box(centre, size)
        mesh.positions.extend(self(*p) for p in box.positions)
        mesh.normals.extend(self(*n) for n in box.normals)


def _portal(parts, bay, z, half, y, h, door, detail):
    """A recessed opening cut into the masonry with a raised arch and inset lattice."""
    bottom, top = y + (0 if door else .15)*h, y + .62*h
    w = min(.49*half, .153*h)
    border = min(.21*w, .035*h)
    rise = min(w, .16*h)
    spring = y + .53*h - rise
    count = 12 if detail else 4
    back, front = z-.74*border, z+.38*border
    wall = parts['Masonry']

    def arch(width, vertical):
        for j in range(count+1):
            t = pi*j/count
            yield -width*cos(t), spring+vertical*sin(t)

    outer = list(arch(w+border, rise+border))
    inner = list(arch(w, rise))

    def rect(x1, y1, x2, y2):
        wall.face(bay(x1, y1, z), bay(x2, y1, z), bay(x2, y2, z), bay(x1, y2, z))

    rect(-half, y, -w-border, top)
    rect(w+border, y, half, top)
    if not door:
        rect(-w-border, y, w+border, bottom)
    for (x, v), (u, t) in zip(outer, outer[1:]):
        wall.face(bay(x, v, z), bay(u, t, z), bay(u, top, z), bay(x, top, z))
    outer = [(-w-border, bottom), *outer, (w+border, bottom)]
    inner = [(-w, bottom), *inner, (w, bottom)]
    for i, (a, b, c, d) in enumerate(zip(inner, inner[1:], outer, outer[1:])):
        band = 'Pillars' if detail and 0 < i <= count and i % 2 else 'Carving'
        parts[band].face(bay(*a, front), bay(*b, front), bay(*d, front), bay(*c, front))
        parts['Shadow'].face(bay(*a, back), bay(*b, back), bay(*b, front), bay(*a, front))
        parts['Pillars'].face(bay(*c, z), bay(*c, front), bay(*d, front), bay(*d, z))
        parts['Screens'].face(bay(0, bottom, back), bay(*b, back), bay(*a, back))
    bay.block(parts['Carving'], (0, bottom-.24*border, z), (2*w+3*border, .55*border, 2*border))
    timber = parts['Lattice']
    count = 4 if detail else 1
    for i in range(1-count, count):
        x = i*w/count
        height = spring-bottom + rise*sqrt(1-(x/w)**2)
        bay.block(timber, (x, bottom+.5*height, back+.17*border),
                  (.27*border, height, .36*border))
    for u in ((.21, .80, 1) if detail else (.80,)):
        bay.block(timber, (0, bottom+u*(spring-bottom), back+.38*border),
                  (2*w, .32*border, .24*border))
    if door and detail:
        for sign in (-1, 1):
            bay.block(timber, (sign*.47*w, bottom+.275*(spring-bottom), back+.56*border),
                      (.92*w, .55*(spring-bottom), .17*border))
            bay.block(parts['Spire'], (sign*.14*w, bottom+.415*(spring-bottom), front-.17*border),
                      (.28*border, 1.56*border, .72*border))


def _roof(parts, bay, y, h, radius, half_angle, last, detail):
    """The curved hip and the lifted corners share the same sampled tile surface."""
    dx, dz = sin(half_angle), cos(half_angle)
    width = .90*radius
    end = (.115 if last else .515)*radius
    steps, cols = (6, 20) if detail else (2, 4)

    def point(i, j, dy=0):
        u, t = 2*i/cols-1, j/steps
        r = width + (end-width)*t
        # Tip up the corners, but meet the terrace on a single plane.
        v = .694 + .306*t**1.65 + .082*(1-t)**2*abs(u)**3
        if detail and i % 2:
            v += .008*(1-t)
        return bay(u*r*dx, y+h*(v+dy), r*dz)

    def seat(k):
        return bay((2*k/cols-1)*.62*radius*dx, y+.664*h, .62*radius*dz)

    for i in range(cols):
        for j in range(steps):
            parts['Eaves'].face(point(i, j), point(i+1, j),
                                point(i+1, j+1), point(i, j+1))
        # Soffit and front lip share the lower edge of the tiles.
        parts['Fascia'].face(point(i, 0, -.042), point(i+1, 0, -.042),
                             point(i+1, 0), point(i, 0))
        # End the soffit inside the lintel, not on the far edge of the
        # concave upper slope, where a flat lower chord can pierce the roof.
        parts['Shadow'].face(seat(i), seat(i+1), point(i+1, 0, -.042), point(i, 0, -.042))
    ridge = parts['Hips']
    for j in range(steps):
        ridge.tube(point(0, j, .006), point(0, j+1, .006), .015*radius, 6 if detail else 4)
    if detail:
        # A projecting corner beam carries a small hanging bronze ornament.
        tip = bay(-.94*radius*dx, y+.811*h, .94*radius*dz)
        ridge.tube(point(0, 0), tip, .013*radius, 6)
        x, v, z = tip
        parts['Spire'].tube(tip, (x, v-.075*h, z), .0025*radius, 4)
        parts['Spire'].tube((x, v-.075*h, z), (x, v-.105*h, z), .012*radius, 6)


def _gallery(parts, bay, level, h, radius, half_angle, balustrade, detail):
    """Place the corner shaft, projecting bracket arms and gallery rails."""
    dx, dz = sin(half_angle), cos(half_angle)
    x, z = -.60*radius*dx, .60*radius*dz
    shaft = parts['Pillars']
    shaft.tube(bay(x, level, z), bay(x, level+.60*h, z), .038*radius, 10 if detail else 6)
    if detail:
        shaft.tube(bay(x, level, z), bay(x, level+.064*h, z), .047*radius, 10)
        shaft.tube(bay(x, level+.53*h, z), bay(x, level+.56*h, z), .044*radius, 10)

    outer = _Bay(bay.angle-half_angle)
    for j in range(3 if detail else 1):
        r = .615 + .041*j
        outer.block(parts['Brackets'], (0, level+(.58+.037*j)*h, r*radius),
                    ((.11+.048*j)*radius, .039*h, (.13+.053*j)*radius))
    parts['Brackets'].tube(bay(x, level+.535*h, z),
                           bay(-.85*radius*dx, level+.72*h, .85*radius*dz), .025*radius, 5)
    if not balustrade:
        return
    railing = parts['Balusters']
    half = .724*radius*dx
    for u in ((.066, .142) if detail else (.142,)):
        railing.tube(bay(-half, level+u*h, .724*radius*dz),
                     bay(half, level+u*h, .724*radius*dz), .011*radius, 5 if detail else 4)
    posts = 4 if detail else 2
    for i in range(posts):
        x = half*(2*i/posts-1)
        end = .183 if i == 0 else .15
        railing.tube(bay(x, level, .724*radius*dz),
                     bay(x, level+end*h, .724*radius*dz), (.022 if i == 0 else .014)*radius, 4)


def _spire(height, r, segments):
    shape = [(0, 0), (.14, 0), (.13, .07), (.094, .11), (.084, .15), (.048, .17)]
    for i in range(7):
        y, width = .16+.075*i, .16-.013*i
        shape.extend([(.045, y+.017), (width, y+.02), (width, y+.039), (.045, y+.06)])
    shape.extend([(.032, .713), (.067, .75), (.072, .79), (.046, .838),
                  (.021, .85), (.012, .945), (0, 1)])
    return lathe([(x*r, (.834+.166*u)*height) for x, u in shape], segments)


def pagoda_meshes(spec, *, detail=True):
    """Each floor wears a smaller roof. Keep storey datums and portals across LODs."""
    n, count = spec.sides, spec.storeys
    theta = pi/n
    r = spec.diameter/2
    base = spec.height*.046
    parts = {k: Mesh() for k in COLORS}
    # Use the same number of sides and corner angles on base, wall, floor and eaves.
    parts['Plinth'] = lathe([(r*x, base*y) for x, y in (
        (0, 0), (1, 0), (1, .14), (.95, .14), (.95, .26), (.91, .26),
        (.91, .38), (.87, .43), (.84, .57), (.84, .70), (.88, .81),
        (.88, .9), (.82, .96), (.82, 1), (0, 1))], n, shift=-theta)
    heights = [1-(1-spec.taper)*i/max(count-1, 1) for i in range(count)]
    parts['Spire'] = _spire(spec.height, r*heights[-1], 16 if detail else 8)
    pitch = (spec.height*.835-base)/sum(heights)
    y = base
    for k, scale in enumerate(heights):
        radius, h = scale*r, scale*pitch
        if k:
            gallery = lathe([(radius*x, y+h*v) for x, v in (
                (0, -.09), (.62, -.09), (.715, -.055), (.77, -.04),
                (.77, -.021), (.778, -.019), (.778, 0), (0, 0))], n, shift=-theta)
            parts['Plinth'].positions.extend(gallery.positions)
            parts['Plinth'].normals.extend(gallery.normals)
        lintel = lathe([(radius*x, y+h*v) for x, v in (
            (.58, .62), (.634, .62), (.634, .647), (.656, .661), (.656, .686),
            (.58, .686), (0, .686))], n, shift=-theta)
        parts['Carving'].positions.extend(lintel.positions)
        parts['Carving'].normals.extend(lintel.normals)
        for j in range(n):
            bay = _Bay(tau*j/n)
            _portal(parts, bay, .58*radius*cos(theta), .58*radius*sin(theta),
                    y, h, k == 0 and j == 0, detail)
            _gallery(parts, bay, y, h, radius, theta, k and spec.balustrade, detail)
            _roof(parts, bay, y, h, radius, theta, k == count-1, detail)
        y += h
    return {key: m for key, m in parts.items() if m.positions}


def pagoda_textures(parts, spec, detail):
    """Project dressed blocks at physical scale onto all vertical stone faces."""
    from city_materials import masonry_maps

    wall = parts['Masonry']
    width = .58*spec.diameter*sin(pi/spec.sides)
    columns = min(12, max(3, round(width/.62)))
    rows = min(120, max(12, 2*round(spec.height/.69)))
    color = masonry_maps(module_m=(width/columns, spec.height/rows), grid=(columns, rows),
                         color=(229, 229, 229), mortar=(135, 135, 135),
                         joint_m=.026*spec.height/rows, relief_m=.006*spec.height/rows,
                         pixels=(192 if detail else 96, rows*(16 if detail else 9))).color
    uv = [(max(0, min(1, .5+(x*nz-z*nx)/width)), 1-y/spec.height)
          for (x, y, z), (nx, _, nz) in zip(wall.positions, wall.normals)]
    return {'Masonry': (uv, material_png(color))}
