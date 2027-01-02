# SPDX-License-Identifier: Apache-2.0
"""A circular stone arch ring. X spans the opening, Y is up, +Z faces the viewer."""

from dataclasses import dataclass
from math import ceil, isfinite

from city_architecture import CircularArch
from city_geometry import Mesh


@dataclass(frozen=True)
class Arch:
    """Clear span and rise refer to the inner curve. Thickness is radial."""

    span: float = 6
    rise: float = 2.2
    spring: float = 1.6
    depth: float = 1.2
    thickness: float = .45
    blocks: int = 23

    def __post_init__(self):
        sizes = (self.span, self.rise, self.spring, self.depth, self.thickness)
        if not all(type(x) in (float, int) and isfinite(x) for x in sizes):
            raise ValueError('拱券尺寸必须为有限数值')
        if not .5 <= self.span <= 200 or not .03 * self.span <= self.rise <= self.span / 2:
            raise ValueError('净跨应为 0.5 至 200 米，矢高应为净跨的 3% 至 50%')
        if not 0 <= self.spring <= 200 or not .05 <= self.depth <= 200:
            raise ValueError('起拱线应高 0 至 200 米，进深应为 0.05 至 200 米')
        if not .03 <= self.thickness <= self.span / 2:
            raise ValueError('券石厚度至少 0.03 米，且不超过净跨的一半')
        if type(self.blocks) is not int or not 3 <= self.blocks <= 151 or not self.blocks % 2:
            raise ValueError('券石数取 3 至 151 的奇数，拱顶留一块拱心石')


COLORS = {'Stone': '#b9ad98', 'Mortar': '#615d54', 'Keystone': '#d4c4a7'}


def _courses(spec, arc):
    """Yield successive cross sections, with the finish of the preceding strip."""
    count = spec.blocks
    # Measure joint width on the inner arc. Limit the bevel on small stones.
    joint = min(.015 / (2 * arc.half_angle * arc.radius), .12 / count)
    recess = min(.025, .08 * spec.depth, .06 * spec.thickness)
    steps = 2 * ceil(12 / count)  # Include the crown even for very few stones.
    for i in range(count):
        key = i == count // 2
        label = 'Keystone' if key else 'Stone'
        depth = spec.depth / 2 if key else spec.depth / 2 - recess
        start = i / count + (joint if i else 0)
        end = (i + 1) / count - (joint if i + 1 < count else 0)
        if i:
            for side in (-1, 1):
                yield 'Mortar', i / count + side * joint / 2, spec.depth / 2 - 2 * recess
        for j in range(steps + 1):
            finish = 'Mortar' if i and j == 0 else label
            yield finish, start + (end - start) * (j / steps), depth


def arch_meshes(spec: Arch, *, detail=True) -> dict[str, Mesh]:
    """Form a single closed shell so recessed joints never open up daylight gaps."""
    arc = CircularArch(spec.span, spec.rise, spec.spring)
    parts = {key: Mesh() for key in (COLORS if detail else ('Stone',))}
    sections = (_courses(spec, arc) if detail else
                (('Stone', i / 24, spec.depth / 2) for i in range(25)))
    previous = None
    for label, t, z in sections:
        ring = (arc.point(t, 0, z), arc.point(t, spec.thickness, z),
                arc.point(t, spec.thickness, -z), arc.point(t, 0, -z))
        if previous is None:
            parts[label].face(*ring)
        else:
            for i in range(4):
                parts[label].face(previous[i - 1], ring[i - 1], ring[i], previous[i])
        previous = ring
    parts['Stone'].face(*reversed(previous))
    return parts
