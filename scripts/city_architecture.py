# SPDX-License-Identifier: Apache-2.0
"""Continuous arch and roof profiles for GLB modelling, in metres, +Y up."""

from dataclasses import dataclass
from math import atan2, cos, isfinite, sin


def _finite(*values):
    if not all(type(x) in (float, int) and isfinite(x) for x in values):
        raise ValueError("构件尺寸和坐标必须是有限数值")


@dataclass(frozen=True)
class CircularArch:
    """A circular intrados through the two springings and the crown.

    Rise is measured from the spring line, not from ground or water. The
    segment can subtend more than half a circle. Keep the apex centred at X=0.
    """

    span: float
    rise: float
    spring: float = 0

    def __post_init__(self):
        _finite(self.span, self.rise, self.spring)
        if self.span <= 0 or self.rise <= 0:
            raise ValueError("净跨和矢高须为正值")

    @property
    def radius(self):
        return self.rise / 2 + self.span ** 2 / (8 * self.rise)

    @property
    def centre_y(self):
        return self.spring + self.rise - self.radius

    @property
    def half_angle(self):
        return 2 * atan2(self.rise, self.span / 2)

    def point(self, t, offset=0, z=0):
        """Move left to right. An outward radial offset gives concentric courses."""
        _finite(t, offset, z)
        if not 0 <= t <= 1 or self.radius + offset <= 0:
            raise ValueError("检查拱券参数位置和半径")
        angle = (2 * t - 1) * self.half_angle
        radius = self.radius + offset
        return radius * sin(angle), self.centre_y + radius * cos(angle), z


@dataclass(frozen=True)
class HipRoof:
    """A four-sided roof with equal pitch, curved slopes and lifted corners.

    Width and depth are the full outside dimensions at the eaves. The four
    slopes meet along shared hips. In plan the ridge has length |width-depth|.
    Faces 0,1,2,3 point towards +Z, +X, -Z, -X respectively.
    """

    width: float
    depth: float
    eave: float
    rise: float
    lift: float = 0
    curvature: float = 0

    def __post_init__(self):
        _finite(self.width, self.depth, self.eave, self.rise, self.lift, self.curvature)
        if min(self.width, self.depth, self.rise) <= 0 or not 0 <= self.lift < self.rise:
            raise ValueError("檐口宽深、屋面升高须为正值，角部起翘应低于正脊")
        if not 0 <= self.curvature <= 1:
            raise ValueError("屋面曲率参数须在 0 到 1 之间")

    @property
    def run(self):
        return min(self.width, self.depth) / 2

    def half_span(self, side):
        if type(side) is not int or not 0 <= side < 4:
            raise ValueError("屋面编号须在 0 到 3 之间")
        return (self.depth if side % 2 else self.width) / 2

    def point(self, side, across, uphill):
        """Across runs from -1 to +1. Uphill runs from 0 (eave) to 1 (ridge)."""
        _finite(across, uphill)
        if not -1 <= across <= 1 or not 0 <= uphill <= 1:
            raise ValueError("坐标超出屋面")
        inset = self.run * uphill
        along = (self.half_span(side) - inset) * across
        out = self.half_span((side + 1) % 4) - inset
        y = self.eave + self.rise * uphill * (1 - self.curvature * (1 - uphill))
        y += self.lift * (1 - uphill) ** 2 * across ** 4
        x, z = ((along, out), (out, -along), (-along, -out), (-out, along))[side]
        return x, y, z

    def tile_run(self, side, along, steps=8):
        """A parallel tile run from an eave to its hip or ridge, without fanning."""
        _finite(along)
        half = self.half_span(side)
        if abs(along) >= half or type(steps) is not int or not 1 <= steps <= 4096:
            raise ValueError("检查瓦垄起点或分段数")
        limit = min(half - abs(along), self.run)
        points = []
        for i in range(steps + 1):
            inset = limit * (i / steps)
            width = half - inset
            a = max(-1, min(1, along / width)) if width > 0 else 0
            points.append(self.point(side, a, inset / self.run))
        return points
