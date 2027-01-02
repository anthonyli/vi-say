# SPDX-License-Identifier: Apache-2.0
"""Wheel-thrown bowl with a foot ring, glazed lip and optional tea."""
from dataclasses import dataclass
from math import atan2, cos, isfinite, pi, sin, tau

from city_kit import lathe, material_png


@dataclass(frozen=True)
class Bowl:
    diameter: float = .2
    height: float = .08
    wall: float = .004
    tea: bool = True

    def __post_init__(self):
        w, h, t = self.diameter, self.height, self.wall
        if (not all(type(v) in (int, float) and isfinite(v) for v in (w, h, t))
                or not .04 <= w <= 1 or not .15*w <= h <= .8*w
                or not .0006 <= t <= min(.055*w, .11*h) or type(self.tea) is not bool):
            raise ValueError('碗口直径 0.04 至 1 米，高为直径的 15% 至 80%，检查胎厚与茶汤开关')


COLORS = {'Porcelain': '#fffdf7', 'Tea': '#d88422'}
FINISHES = {'Porcelain': (.22, 0), 'Tea': (.09, 0)}


def bowl_meshes(spec, *, detail=True):
    """An elliptical section and its normal offset give a constant wall thickness."""
    r, h, t = spec.diameter/2, spec.height, spec.wall
    a, b = .68*r, .85*h - t/2
    n, sides = (32, 128) if detail else (8, 40)
    # Hollow underside and a narrow unbroken foot sit on Y=0.
    section = [(r*x, h*y) for x, y in (
        (0, .072), (.235, .072), (.247, .062), (.253, .011), (.26, 0),
        (.292, 0), (.301, .011), (.309, .138), (.32, .15))]
    lining = []
    for i in range(n+1):
        angle = pi*i/(2*n)
        x, y = .32*r + a*sin(angle), .15*h + b*(1-cos(angle))
        if i:
            section.append((x, y))
        # Inward normal is (-dy, dr), normalized to length t.
        nx, ny = -b*sin(angle), a*cos(angle)
        length = (nx*nx + ny*ny)**.5
        lining.append((x + t*nx/length, y + t*ny/length))
    half = t/2
    rim = 10 if detail else 4
    section.extend((r-half + half*cos(pi*j/rim), h-half + half*sin(pi*j/rim))
                   for j in range(1, rim))
    section.extend(reversed(lining))
    section.append((0, .15*h+t))
    parts = {'Porcelain': lathe(section, sides, smooth=True)}
    if spec.tea:
        # Wet edge reuses the exact ring on the inside wall. The liquid is one
        # visible free surface; its centre is lower than the meniscus.
        edge, level = lining[n*3//4]
        lift = min(.0012, .018*h)
        surface = [(edge, level), (edge-lift, level-.86*lift),
                   (edge-3*lift, level-lift), (0, level-lift)]
        parts['Tea'] = lathe(surface, sides, smooth=True)
    return parts


def _paint(detail):
    """Sample cobalt petals, tendrils and twin rim bands in cylindrical coordinates."""
    import numpy as np

    w, h = (1536, 384) if detail else (512, 128)
    u = (np.arange(w)[None, :] + .5)/w
    y = 1 - (np.arange(h)[:, None] + .5)/h
    angle = tau*12*u
    # A scrolling stem has twelve blossoms, each with an eight-lobed outline.
    x = ((12*u+.5) % 1 - .5)*2
    v = (y-.553)/.203
    phi = np.arctan2(v, x)
    radius = np.hypot(v, x)
    petals = radius/(.72+.19*np.cos(8*phi))

    def line(distance, width):
        return np.clip(.5+(width-np.abs(distance))*h, 0, 1)

    bands = sum(line(y-level, width) for level, width in (
        (.10, .011), (.29, .006), (.313, .013), (.807, .013), (.833, .005),
        (.895, .012), (.951, .004)))
    leaf = line((petals-1)*.16, .009) + line((petals-.76)*.16, .004)
    leaf += line((radius-.15)*.16, .015)
    leaf += .27*np.clip((1-petals)*7, 0, 1)*(1+np.cos(8*phi))
    stem = line((v-.56*np.sin(angle))*.18, .009) * (np.abs(x) > .6)
    curls = line(y-.864-.021*np.sin(3*angle), .007)
    pigment = np.clip(leaf+bands+stem+curls, 0, 1)
    pigment *= .94+.042*np.sin(3*angle + 22*y)+.018*np.cos(37*angle-148*y)
    glaze = np.array([245, 249, 247])
    return material_png(glaze + pigment[..., None]*(np.array([12, 60, 129])-glaze))


def bowl_textures(parts, spec, detail):
    uv = []
    pos = parts['Porcelain'].positions
    for i in range(0, len(pos), 3):
        triangle = pos[i:i+3]
        us = [.5 + atan2(x, z)/tau for x, _, z in triangle if x or z]
        # Put both copies of the back seam on the edge of their own chart.
        if max(us)-min(us) > .5:
            us = [1 if u < 1e-6 else 0 if u > 1-1e-6 else u for u in us]
        # Give each pole triangle its own local centre instead of stretching
        # the back half of the pattern across the foot.
        centre = sum(us)/len(us)
        values = iter(us)
        for x, y, z in triangle:
            uv.append((next(values) if x or z else centre, 1-y/spec.height))
    textures = {'Porcelain': (uv, _paint(detail))}
    if 'Tea' in parts:
        import numpy as np
        pos = parts['Tea'].positions
        diameter = 2*max(x for x, _, _ in pos)
        uv = [(.5+x/diameter, .5+z/diameter) for x, _, z in pos]
        # The tea is shallower near the lip, where light reaches more of the porcelain.
        f = np.linspace(-1, 1, 128)
        deep = np.clip(1-np.hypot(f[:, None], f[None, :])**4, 0, 1)**.55
        textures['Tea'] = (uv, material_png(255 - deep[..., None]*[82, 132, 157]))
    return textures
