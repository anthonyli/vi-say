# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_route import route_legs


class RouteLegsTest(unittest.TestCase):
    def roads(self):
        return [
            dict(cls='minor', path=[[0, 0], [0, 30], [0, 60]]),
            dict(cls='minor', path=[[0, 60], [30, 60], [60, 60]]),
            dict(cls='rail', path=[[0, 0], [60, 60]]),
            dict(cls='minor', path=[[500, 500], [530, 500]]),
        ]

    def test_follows_roads_around_the_corner(self):
        legs = route_legs(self.roads(), [[0, 0], [60, 60]])
        self.assertIsNone(legs[0])
        path = legs[1]
        self.assertEqual(path[0], [0, 0])
        self.assertEqual(path[-1], [60, 60])
        self.assertIn([0, 60], path)  # goes via the corner; the rail diagonal is not drivable

    def test_unreachable_or_far_stop_has_no_leg(self):
        self.assertIsNone(route_legs(self.roads(), [[0, 0], [515, 500]])[1])
        self.assertIsNone(route_legs(self.roads(), [[0, 0], [900, 900]])[1])

    def test_no_roads(self):
        self.assertEqual(route_legs([], [[0, 0], [5, 5]]), [None, None])

    def test_stops_snap_to_long_road_segments_and_preserve_the_corner(self):
        roads = [dict(cls='primary', path=[[0, 0], [180, 0], [180, 180]])]
        path = route_legs(roads, [[90, 0], [180, 90]])[1]
        self.assertEqual(path, [[90, 0], [180, 0], [180, 90]])
        # Traverse a single edge in reverse, joining the road at each projection.
        path = route_legs(roads, [[140, 10], [80, -5]])[1]
        self.assertEqual(path, [[140, 10], [140, 0], [80, 0], [80, -5]])
        repeated = [[90, 0], [90, 0]]
        self.assertEqual(route_legs(roads, repeated)[1], repeated)
        self.assertIsNone(route_legs(roads, [[90, -61], [180, 90]])[1])

    def test_projection_does_not_connect_separate_roads_at_a_crossing(self):
        roads = [dict(path=[[-200, 0], [200, 0]]), dict(path=[[0, -200], [0, 200]])]
        self.assertIsNone(route_legs(roads, [[1, 0], [0, 1]])[1])


if __name__ == '__main__':
    unittest.main()
