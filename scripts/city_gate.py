# SPDX-License-Identifier: Apache-2.0
"""A two-post stone gateway with projecting lintels. Metres, +Y up, +Z front."""
from dataclasses import dataclass
from math import cos, pi, sin

from city_geometry import Mesh, _number
from city_kit import lathe
from city_panel import Panel, panel_meshes


@dataclass(frozen=True)
class Gate:
    span: float = 4
    height: float = 6
    post: float = .5

    def __post_init__(self):
        if (not all(map(_number, (self.span, self.height, self.post)))
                or not .15 <= self.post <= 2
                or not 5 <= self.span / self.post <= 16
                or not 8 <= self.height / self.post <= 30):
            raise ValueError('柱宽 0.15 至 2 米，柱身间净距为柱宽的 5 至 16 倍，通高为柱宽的 8 至 30 倍')


COLORS = {
    'Bases': '#8b8479', 'Posts': '#b9b1a4', 'Lintels': '#a79f91',
    'Brackets': '#978f80', 'Mouldings': '#c9c2b1', 'Relief': '#d8cdb6',
    'Print': '#ffffff', 'Edges': '#736959', 'Back': '#867f76',
}


def _bracket(mesh, side, edge, y, p, detail):
    """Extrude a quarter ellipse under the beam. Rotate for the opposite post."""
    steps = 16 if detail else 4
    for i in range(steps + 1):
        t = pi / 2 * i / steps
        x = side * (edge - 1.8*p*(1-cos(t)))
        bottom = y - p*(1.23 - 1.1*sin(t))
        z = side * .32*p
        section = [(x, bottom, z), (x, y, z), (x, y, -z), (x, bottom, -z)]
        if i == 0:
            mesh.face(*reversed(section))
        else:
            for j in range(4):
                mesh.face(prev[j-1], prev[j], section[j], section[j-1])
        prev = section
    mesh.face(*section)


def _scroll(mesh, x, y, z, radius):
    """Sweep a tapering triangular relief into the stone on both façades."""
    for i in range(33):
        u = i / 32
        a = u * 3*pi
        r = radius * (1 - .88*u)
        w = radius * (.14 - .085*u)
        dx, dy = cos(a), sin(a)
        section = [(x + (r+dr)*dx, y + (r+dr)*dy, z+dz)
                   for dr, dz in ((w, -.4*w), (0, w), (-w, -.4*w))]
        if not i:
            mesh.face(*section)
        else:
            for j in range(3):
                mesh.face(prev[j], prev[j-1], section[j-1], section[j])
        prev = section
    mesh.face(*reversed(section))


def gate_meshes(spec: Gate, *, detail=True) -> dict[str, Mesh]:
    """Keep the post centres, clear opening, plaque and finial tips fixed for both LODs."""
    parts = {k: Mesh() for k in COLORS}
    p, span, h = spec.post, spec.span, spec.height
    beam = h - 4*p
    centre = beam + 1.32*p
    foot, head = 1.7*p, h-1.18*p
    trim = parts['Mouldings']
    # Two through-beams and the recessed tablet field between the posts.
    parts['Lintels'].box((0, centre, 0), (span, 1.24*p, .52*p))
    for y in (beam + .35*p, beam + 2.29*p):
        parts['Lintels'].box((0, y, 0), (span + 3.4*p, .7*p, .86*p))
        trim.box((0, y + .26*p, 0), (span + 3.56*p, .1*p, .95*p))
    # The integral front face is the only surface carrying the optional inscription.
    plaque = panel_meshes(Panel(.56*span, 1.03*p, .18*p, upright=True), detail=detail)
    for name, mesh in plaque.items():
        mesh.positions = [(x, y+centre-.515*p, z+.34*p) for x, y, z in mesh.positions]
        parts[name] = mesh

    cap = lathe([(r*p, h-v*p) for r, v in
                 ((0, .96), (.47, .96), (.47, .82), (.32, .73), (.46, .55),
                  (.43, .34), (.22, .15), (0, 0))], 20 if detail else 8)
    for side in (-1, 1):
        x = side * (span+p)/2
        for lo, hi, width in ((0, .26, 2), (.26, .45, 1.84), (.45, 1.28, 1.47),
                              (1.28, 1.53, 1.71), (1.53, 1.7, 1.31)):
            parts['Bases'].box((x, (lo+hi)*p/2, 0), (width*p, (hi-lo)*p, (width+.4)*p))
        parts['Posts'].box((x, (foot+head)/2, 0), (p, head-foot, 1.12*p))
        trim.box((x, h-1.07*p, 0), (1.19*p, .22*p, 1.24*p))
        trim.positions.extend((u+x, v, z) for u, v, z in cap.positions)
        trim.normals.extend(cap.normals)
        _bracket(parts['Brackets'], side, span/2, beam, p, detail)
        if detail:
            for z in (-.56*p, .56*p):
                for offset in (-.39, .39):
                    trim.box((x+offset*p, (foot+head)/2, z), (.052*p, head-foot-.2*p, .07*p))
            _scroll(parts['Relief'], side*(span/2-.34*p), beam-.29*p, .32*p, .18*p)
            _scroll(parts['Relief'], side*.39*span, centre, .26*p, .36*p)
    if detail:
        relief = parts['Relief']
        relief.positions += [(-x, y, -z) for x, y, z in relief.positions]
        relief.normals += [(-x, y, -z) for x, y, z in relief.normals]
    return {k: m for k, m in parts.items() if m.positions}
