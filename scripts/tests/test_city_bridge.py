# SPDX-License-Identifier: Apache-2.0
"""The deck, inclined arches and hangers share a datum at both mesh resolutions."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_bridge import ArchBridge, bridge_meshes
from city_model import build
from city_roam import read_glb


SAMPLES = [ArchBridge(), ArchBridge(span=48, spans=1, width=10, deck_height=5, rise=8, hangers=8)]


class CityBridge(unittest.TestCase):
    def test_dimensions_and_pier_contacts(self):
        with tempfile.TemporaryDirectory() as folder:
            for spec in SAMPLES:
                length = spec.span * spec.spans
                for mode in ('street', 'close'):
                    path = Path(folder) / f'{length}-{mode}.glb'
                    build(dict(kind='arch_bridge', dimensions=asdict(spec)), path, detail=mode)
                    glb = read_glb(path)
                    bounds = {glb['materials'][p['material']]['name']: glb['accessors'][p['attributes']['POSITION']]
                              for mesh in glb['meshes'] for p in mesh['primitives']}
                    np.testing.assert_allclose(np.min([a['min'] for a in bounds.values()], axis=0),
                                               [-length/2, 0, -spec.width/2])
                    np.testing.assert_allclose(np.max([a['max'] for a in bounds.values()], axis=0),
                                               [length/2, spec.deck_height+spec.rise, spec.width/2])
                    self.assertEqual(bounds['Piers']['max'][1], bounds['Deck']['min'][1])
                    self.assertEqual(bounds['Deck']['max'][1], bounds['Ribs']['min'][1])

    def test_ribs_are_closed_and_all_hangers_meet_both_ends(self):
        for spec in SAMPLES:
            for detail in (False, True):
                parts = bridge_meshes(spec, detail=detail)
                rib = parts['Ribs'].positions
                edges = Counter()
                for i in range(0, len(rib), 3):
                    a, b, c = rib[i:i+3]
                    edges.update([(a, b), (b, c), (c, a)])
                self.assertTrue(all(n == edges[b, a] == 1 for (a, b), n in edges.items()))
                # Each prism has four triangles per side. Inspect the centres of both caps.
                bars = np.array(parts['Hangers'].positions).reshape(-1, 12*(8 if detail else 4), 3)
                self.assertEqual(len(bars), 2 * spec.hangers * spec.spans)
                seats = {}
                for x, y, z in rib:
                    seats.setdefault((x, z > 0), set()).add((y, z))
                for bar in bars:
                    foot, head = bar[6], bar[9]
                    self.assertLess(foot[1], spec.deck_height)
                    self.assertEqual(foot[0], head[0])
                    self.assertLess(abs(head[2]), abs(foot[2]))
                    corners = sorted(seats[head[0], head[2] > 0])
                    self.assertEqual(len(corners), 4)
                    np.testing.assert_allclose(np.mean(corners, axis=0), head[1:])

    def test_reject_bad_dimensions_and_counts(self):
        for fields in [dict(span=float('nan')), dict(width=90), dict(hangers=0), dict(hangers=5.5),
                       dict(spans=False), dict(deck_height=-2), dict(rise=2)]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                ArchBridge(**fields)
