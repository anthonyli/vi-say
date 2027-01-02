# SPDX-License-Identifier: Apache-2.0
"""Twin rims on a horizontal axle with independently suspended cabins."""
from dataclasses import dataclass
from math import cos, radians, sin, tau

from city_geometry import Mesh, _number
from city_kit import lathe


@dataclass(frozen=True)
class Wheel:
    radius: float = 24
    cabins: int = 24
    cabin_diameter: float = 2.4
    clearance: float = 1.5
    phase_deg: float = 0

    def __post_init__(self):
        r, d = self.radius, self.cabin_diameter
        if (not all(map(_number, (r, d, self.clearance, self.phase_deg))) or not 6 <= r <= 120
                or type(self.cabins) is not int or not 6 <= self.cabins <= 96
                or not .6 <= d <= min(6, .25*r) or not .2 <= self.clearance <= r):
            raise ValueError('检查摩天轮半径、厢径、离地间距和相位，轿厢数为 6 至 96 的整数')
        # Allow for diagonal neighbours as the wheel turns, including the window frames.
        if 2*r*sin(tau/(2*self.cabins)) < 1.5*d:
            raise ValueError('轿厢间距不足，请调小直径或减少轿厢')


COLORS = {'Steel': '#536778', 'Rims': '#ebaa56', 'Spokes': '#acb9c6',
          'Shell': '#c64932', 'Glass': '#295870', 'Trim': '#fbdfac'}


def _hoop(mesh, radius, height, z, thickness, detail):
    sides, steps = (8, 192) if detail else (4, 48)
    rings = []
    for i in range(steps):
        a = tau*i/steps
        cross = [(radius+thickness*cos(tau*j/sides), z+thickness*sin(tau*j/sides))
                 for j in range(sides)]
        rings.append([(r*sin(a), height+r*cos(a), depth) for r, depth in cross])
    for i, row in enumerate(rings):
        prev = rings[i-1]
        for j in range(sides):
            mesh.face(prev[j-1], prev[j], row[j], row[j-1])


def _cabin(d, detail):
    # The pivot is the origin. The top of the pod hangs below the bearing.
    sides = 16 if detail else 8
    def turn(profile):
        return lathe([(r*d, (y-1.15)*d) for r,y in profile], sides, smooth=True)
    shell = turn([(0, 0), (.28, 0), (.44, .14), (.47, .25)])
    dome = turn([(.45, .76), (.35, .92), (.18, .99), (0, 1)])
    shell.positions.extend(dome.positions)
    shell.normals.extend(dome.normals)
    shell.tube((0, -.2*d, 0), (0, 0, 0), .045*d, sides)
    glass = turn([(.47, .25), (.5, .46), (.49, .64), (.45, .76)])
    parts = dict(Shell=shell, Glass=glass)
    if detail:
        trim = parts['Trim'] = Mesh()
        for i in range(8):
            a = tau*i/8
            frame = [(r*d*sin(a), (y-1.15)*d, r*d*cos(a))
                     for r,y in [(.47, .25), (.5, .46), (.49, .64), (.45, .76)]]
            for p,q in zip(frame, frame[1:]):
                trim.tube(p, q, .013*d, 5)
    return parts


def wheel_meshes(spec, *, detail=True):
    r, d, n = spec.radius, spec.cabin_diameter, spec.cabins
    h, gap = r+1.15*d+spec.clearance, .63*d+.015*r
    sides = 8 if detail else 4
    template = _cabin(d, detail)
    parts = {name: Mesh() for name in ('Steel', 'Rims', 'Spokes', *template)}
    steel, rims, spokes = parts['Steel'], parts['Rims'], parts['Spokes']
    def point(i, z, radius=r):
        a = radians(spec.phase_deg % 360) + tau*i/n
        return radius*sin(a), h+radius*cos(a), z

    axle = gap+.09*r
    steel.tube((0, h, -axle), (0, h, axle), .075*r, 32 if detail else 12)
    for side in (-1, 1):
        z = gap*side
        for x in (-.39*r, .39*r):
            foot = (x, .035*r, 1.25*axle*side)
            steel.box(foot, (.12*r, .07*r, .12*r))
            steel.tube(foot, (0, h, axle*side), .03*r, sides)
        _hoop(rims, r, h, z, .008*r, detail)
        if detail:
            _hoop(rims, .93*r, h, z, .006*r, detail)
        for i in range(n):
            if detail:
                for j in (-.5, .5):
                    rims.tube(point(i, z), point(i+j, z, .93*r), .003*r, 5)
            spokes.tube((0, h, z), point(i, z), .003*r, sides)
    for i in range(n):
        steel.tube(point(i, -gap), point(i, gap), min(.004*r, .05*d), sides)
        x, y, _ = point(i, 0)
        # Translate the cabin, never rotate its local up axis with the wheel.
        for key, part in template.items():
            parts[key].positions.extend((x+u, y+v, w) for u,v,w in part.positions)
            parts[key].normals.extend(part.normals)
    return parts
