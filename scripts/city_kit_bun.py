# SPDX-License-Identifier: Apache-2.0
"""A single closed, hand-pleated bun with an optional pan-seared base."""
from dataclasses import dataclass
from math import cos, hypot, isfinite, sin, tau

from city_geometry import Mesh
from city_kit import material_png


@dataclass(frozen=True)
class Bun:
    diameter: float = .08
    height: float = .054
    pleats: int = 12
    pan_fried: bool = True
    flipped: bool = False

    def __post_init__(self):
        d, h = self.diameter, self.height
        if (not all(type(v) in (int, float) and isfinite(v) for v in (d, h))
                or not .02 <= d <= .4 or not .35*d <= h <= 1.1*d
                or type(self.pleats) is not int or not 6 <= self.pleats <= 24
                or type(self.pan_fried) is not bool or type(self.flipped) is not bool):
            raise ValueError('面点直径 0.02 至 0.4 米，高为直径的 35% 至 110%，褶数 6 至 24，煎制和翻面用布尔值')


COLORS = {'Dough': '#fff2d8', 'Crust': '#fff2d8'}
FINISHES = {'Dough': (.64, 0), 'Crust': (.38, 0)}


def _ring(spec, sides, radius, height, gather):
    # Narrow creases turn inwards towards the dimple. Their pinched tips dip
    # below the ridges. The pinch leans off centre, while the base stays flat.
    points = []
    depth = min(.065*spec.height, .058*spec.diameter)*min(1., radius/.52)*gather
    for i in range(sides):
        angle = tau*i/sides
        phase = spec.pleats*(angle + .031*sin(2*angle) + .012*sin(5*angle)) + 2.1*gather
        # A small flat on each ridge holds the exact height at both resolutions.
        # Crowded pleats must be shallower near the pinch to avoid folding through it.
        valley = max(0., (.5 + .5*cos(phase))**2 - .01)*min(1., 11/spec.pleats)
        uneven = .035*sin(3*angle) + .019*sin(5*angle + 1.1)
        r = spec.diameter*.5*radius*(1 + gather*(uneven - .16*valley))
        y = spec.height*height - depth*valley
        x, z = r*sin(angle) + spec.diameter*.08*max(0., height-.65), r*cos(angle)
        # Rotate the entire solid by pi about X, keeping the new base at Y=0.
        points.append((x, spec.height-y, -z) if spec.flipped else (x, y, z))
    return points


def bun_meshes(spec, *, detail=True):
    # Radius, elevation, pleat depth. The crown contacts the table after a flip.
    section = [(0, 0, 0), (.63, 0, 0), (.74, .014, 0), (.82, .06, 0),
               (.91, .15, 0), (.98, .28, 0), (1, .4, 0), (.965, .54, .09),
               (.89, .65, .26), (.74, .75, .48), (.56, .83, .69), (.39, .906, .86),
               (.26, .975, 1), (.19, 1, 1), (.12, .97, .86), (.075, .91, .46), (0, .9, 0)]
    sides = spec.pleats * (14 if detail else 6)
    rings = [_ring(spec, sides, *s) for s in section]
    parts = {'Dough': Mesh()}
    if spec.pan_fried:
        parts['Crust'] = Mesh()
    for i, (low, high) in enumerate(zip(rings, rings[1:])):
        mesh = parts['Crust'] if spec.pan_fried and i < 4 else parts['Dough']
        for j in range(sides):
            a, b, c, d = low[j-1], low[j], high[j], high[j-1]
            if a != b:
                mesh.face(a, b, c)
            if c != d:
                mesh.face(a, c, d)
    # Smooth across the material boundary as well as across each ring.
    sums = {}
    for mesh in parts.values():
        for p, normal in zip(mesh.positions, mesh.normals):
            total = sums.setdefault(p, [0., 0., 0.])
            for k in range(3):
                total[k] += normal[k]
    normals = {p: tuple(c/hypot(*v) for c in v) for p, v in sums.items()}
    for mesh in parts.values():
        mesh.normals = [normals[p] for p in mesh.positions]
    return parts


def bun_textures(parts, spec, detail):
    """Bake mottled browning in the base itself, with no overlapping decals."""
    if 'Crust' not in parts:
        return {}
    import numpy as np
    from PIL import Image

    n = 384 if detail else 96
    rng = np.random.default_rng(42)

    def grain(size):
        patch = Image.fromarray(rng.standard_normal((size, size), dtype=np.float32))
        return np.asarray(patch.resize((n, n), Image.Resampling.BICUBIC))

    t = (np.arange(n) + .5)*2/n - 1
    radius = np.hypot(t[:, None], t[None, :])
    flecks = .09*grain(9) + .14*grain(38) + .11*grain(94) + .055*grain(n)
    toast = np.clip(.45 + .26*np.exp(-((radius-.59)/.16)**2) + flecks, 0, 1)
    # Return smoothly to the surrounding dough colour before the shared rim.
    fade = np.clip((.89-radius)*6, 0, 1)[..., None]
    image = material_png(255 - fade*([0, 35, 104] + toast[..., None]*[127, 177, 146]))
    uv = [(.5+x/spec.diameter, .5+(-z if spec.flipped else z)/spec.diameter)
          for x, _, z in parts['Crust'].positions]
    return {'Crust': (uv, image)}
