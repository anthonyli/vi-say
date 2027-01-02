# SPDX-License-Identifier: Apache-2.0
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from city_arc_fit import fit_pose


def project(pose, point):
    """Forward projection from the eye, independent of the inverse fit."""
    x, y, z, yaw, pitch, distance = pose
    right = (math.cos(yaw), 0, -math.sin(yaw))
    back = (math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch))
    up = (-math.sin(yaw) * math.sin(pitch), math.cos(pitch), -math.cos(yaw) * math.sin(pitch))
    eye = [p + distance * b for p, b in zip((x, y, z), back)]
    delta = [p - e for p, e in zip(point, eye)]

    def dot(axis):
        return sum(a * d for a, d in zip(axis, delta))

    scale = 360 / math.tan(math.radians(18.5)) / -dot(back)
    return 640 + scale * dot(right), 360 - scale * dot(up)


class CityArcFit(unittest.TestCase):
    def test_frontal_rim_exact_for_flight_and_custom_arc(self):
        for arc in [(540, 232, 460), (410, 175, 310), (200, 88, 288)]:
            pose = fit_pose(1.7, -.25, arc)
            half, top, base = arc
            angle = 2 * math.atan((base - top) / half)
            for t in (-1, 0, 1):
                p = (1.7 * math.sin(t * angle), 1.7 * math.cos(t * angle), -.25)
                px, py = project(pose, p)
                self.assertAlmostEqual(px, 640 + t * half)
                self.assertAlmostEqual(py, base if t else top)

    def test_horizontal_rim_follows_guide_after_yaw(self):
        for arc, pitch, yaw in [((540, 232, 460), 1.53, .93), ((360, 155, 307), 1.46, -.42)]:
            pose = fit_pose(.37, .48, arc, plane="xz", pitch=pitch, yaw=yaw)
            half, top, base = arc
            radius = (half ** 2 + (base - top) ** 2) / (2 * (base - top))
            for i in range(-40, 41):
                # Locate each screen column on the far edge of the actual 3D circle.
                x = i * half / 41
                low, high = -math.pi / 2, math.pi / 2
                for _ in range(36):
                    mid = (low + high) / 2
                    p = (.37 * math.sin(mid - yaw), .48, -.37 * math.cos(mid - yaw))
                    px, py = project(pose, p)
                    if px < 640 + x:
                        low = mid
                    else:
                        high = mid
                self.assertAlmostEqual(px, 640 + x, places=6)
                self.assertAlmostEqual(py, top + radius - math.sqrt(radius ** 2 - x ** 2), delta=1)

    def test_invalid_or_unreachable_guides(self):
        for args in (dict(arc=[20, 300]), dict(arc=[20, 145, 185]), dict(arc=[640, 40, 80]),
                     dict(arc=[80, 40, math.inf]), dict(plane="xz", pitch=.08),
                     dict(plane="xz", pitch=1.54), dict(plane="xy", yaw=.1), dict(yaw=math.nan)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                fit_pose(1, 0, **args)
        for radius in (0, -1, math.nan, True):
            with self.assertRaises(ValueError):
                fit_pose(radius, 0)

    def test_cli_runs_without_site_packages(self):
        cmd = [sys.executable, "-S", str(SCRIPTS / "city_arc_fit.py"), "--plane", "xz",
               "--radius", ".32", "--level", ".12", "--pitch", "1.5"]
        result = subprocess.check_output(cmd, text=True)
        self.assertEqual(json.loads(result), fit_pose(.32, .12, (540, 232, 460), plane="xz", pitch=1.5))


if __name__ == "__main__":
    unittest.main()
