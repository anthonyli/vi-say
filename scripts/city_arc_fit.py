# SPDX-License-Identifier: Apache-2.0
"""Fit one roam-camera pose to a circular rim for a 1280 × 720 match cut."""

import argparse
import json
import math
from statistics import fmean


# Same vertical field of view and pitch limit as roam-camera.mjs.
FOCAL = 360 / math.tan(math.radians(37) / 2)
FLIGHT = (540, 232, 460)


def _horizontal(half, top, arc_radius, pitch):
    """Back-project the 81 arcCoverage rays onto the horizontal rim plane.

    Scale that plane by focal length / camera distance. Then the unknowns
    are a circle centre on the symmetry axis and its radius. At each centre
    the least-squares radius is just the mean distance to the samples.
    """
    sine, cosine = math.sin(pitch), math.cos(pitch)
    points = []
    for i in range(-40, 41):
        x = half * i / 41
        y = top + x * x / (arc_radius + math.sqrt(arc_radius ** 2 - x * x))
        divisor = sine - (360 - y) * cosine / FOCAL
        if divisor <= 0:
            raise ValueError("交接弧超出水平圆面可见范围，请增大俯角")
        points.append((x * sine / divisor, (y - 360) / divisor))

    # Start from the overhead view. One Gauss-Newton step updates only the
    # centre, after removing the mean radius and its derivative.
    centre = top + arc_radius - 360
    for _ in range(20):
        distances = [math.hypot(x, centre - z) for x, z in points]
        radius = fmean(distances)
        if min(distances) <= 0:
            break
        slopes = [(centre - z) / d for (_, z), d in zip(points, distances)]
        mean = fmean(slopes)
        scale = sum((s - mean) ** 2 for s in slopes)
        if scale < 1e-20:
            break
        step = sum((d - radius) * (s - mean) for s, d in zip(slopes, distances)) / scale
        if abs(step) < 1e-8:
            return centre, radius
        centre -= step
    raise ValueError("水平圆缘机位拟合未收敛，请增大俯角或调整交接弧")


def fit_pose(radius, level, arc=FLIGHT, *, plane="xy", pitch=0, yaw=0):
    """Return [target X,Y,Z, yaw, pitch, distance] for a centred XY or XZ rim."""
    if not isinstance(arc, (list, tuple)) or len(arc) != 3:
        raise ValueError("交接弧须为 [半宽, 弧顶纵坐标, 端点纵坐标]")
    if not all(type(x) in (float, int) and math.isfinite(x) for x in (radius, level, *arc, pitch, yaw)):
        raise ValueError("尺寸、坐标和角度必须是有限数值")
    half, top, base = arc
    if radius <= 0 or not (0 < half < 640 and 0 < top < base < 720 and base - top <= half):
        raise ValueError("圆缘半径须为正，交接弧应在画内且矢高不超过半宽")
    rise = base - top
    arc_radius = (half ** 2 + rise ** 2) / (2 * rise)
    if plane == "xy" and pitch == yaw == 0:
        scale = radius / arc_radius
        pose = [0, (top + arc_radius - 360) * scale, level, 0, 0, FOCAL * scale]
    elif plane == "xz" and 0 < pitch <= 1.53:
        centre, fitted = _horizontal(half, top, arc_radius, pitch)
        scale = radius / fitted
        offset = -centre * scale
        pose = [offset * math.sin(yaw), level, offset * math.cos(yaw), yaw, pitch, FOCAL * scale]
    else:
        raise ValueError("正视 XY 圆缘时两角均为零，俯视 XZ 圆缘时俯角须在 (0, 1.53] 弧度内")
    if pose[-1] <= 0 or not all(map(math.isfinite, pose)):
        raise ValueError("尺寸超出可用范围")
    return pose


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="计算三维漫游中圆缘对齐交接弧的单个机位")
    parser.add_argument("--radius", type=float, required=True, help="模型圆缘半径")
    parser.add_argument("--plane", choices=("xy", "xz"), required=True, help="正视 xy 或俯视 xz")
    parser.add_argument("--level", type=float, default=0, help="圆心所在的 Z 或 Y 坐标，默认 0")
    parser.add_argument("--arc", type=float, nargs=3, metavar=("HALF", "TOP", "BASE"),
                        default=FLIGHT, help="半宽、弧顶和端点纵坐标，默认全国飞弧")
    parser.add_argument("--pitch", type=float, default=0, help="俯角，弧度")
    parser.add_argument("--yaw", type=float, default=0, help="方位角，弧度")
    try:
        print(json.dumps(fit_pose(**vars(parser.parse_args()))))
    except ValueError as error:
        parser.error(str(error))
