# SPDX-License-Identifier: Apache-2.0
import base64
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from city_geometry import Mesh, glb_bytes
from city_live import read_traffic
from city_live_glb import read
from city_traffic import build_traffic, flow_attribute


def example():
    return dict(paths=[
        dict(points=[[0, 0, 0], [60, 3, 0], [60, 3, -50]], lane=2, speed=6),
        dict(points=[[-100, 1, 30], [100, 1, 30]], lane=20, speed=3)
    ], actors=[
        dict(id=1, path=0, origin=[0, 0, 2], yaw=math.pi/2),
        dict(id=2, path=0, origin=[60, 3, -50], yaw=0, body='bus'),
        dict(id=3, path=1, origin=[-100, 1, 50], yaw=0, body='ship', length=12)
    ])


class TrafficTests(unittest.TestCase):
    def test_reader_and_standalone_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script = shutil.copy(ROOT / 'scripts/city_traffic.py', root)
            source, target = root/'routes.json', root/'traffic.json'
            source.write_text(json.dumps(example()))
            subprocess.run([sys.executable, '-I', script, source, '--output', target], cwd=root, check=True)
            self.assertEqual(read_traffic(target), build_traffic(example()))

    def test_round_trip_tangent_height_and_speed(self):
        data = build_traffic(example())
        for path in data['paths']:
            keys = path['knots']
            self.assertEqual(keys[0][1:4], keys[-1][1:4])
            self.assertEqual(keys[0][5:], keys[-1][5:])
            self.assertAlmostEqual(keys[-1][4]-keys[0][4], math.tau)
            for a, b in zip(keys, keys[1:]):
                self.assertLessEqual(abs(a[4]-b[4]), math.radians(5.01))
                self.assertGreater(b[0], a[0])
        road, river = data['paths']
        self.assertEqual(data['actors'][1]['offset'], road['duration']/2)
        self.assertEqual(road['knots'][0][1:4], [0, 0, 2])
        # The same sloping road, on both sides, has the same world-space grade.
        for z in (-2, 2):
            sample = next(k for k in road['knots'] if k[3] == z and abs(k[1]-6) < 1e-8)
            self.assertAlmostEqual(sample[5], .05)
            self.assertAlmostEqual(sample[6], 0)
        self.assertAlmostEqual(river['knots'][0][4], 0)
        self.assertTrue(all(k[2] == 1 and k[5:] == [0, 0] for k in river['knots']))
        speeds = [math.dist(a[1:4], b[1:4])/(b[0]-a[0]) for a, b in zip(river['knots'], river['knots'][1:])]
        self.assertAlmostEqual(max(speeds), 3)
        self.assertAlmostEqual(min(speeds), .35*3)

    @unittest.skipUnless(shutil.which('node'), 'Node required to sample the player')
    def test_player_wrap_and_seek(self):
        player = ROOT / 'assets/city-story/live-motion.mjs'
        js = """
            import {readFileSync} from 'node:fs';
            import {strict as assert} from 'node:assert';
            const {sampleTraffic} = await import(process.argv[1]);
            const data = JSON.parse(readFileSync(0, 'utf8'));
            const at = t => sampleTraffic(data, t, new Float32Array((data.maxId + 1)*8));
            for (const a of data.actors) {
                const j = a.id*8, period = data.paths[a.path].duration;
                const start = at(0), loop = at(period), before = at(-.0001);
                assert.deepEqual(start.slice(j,j+8), loop.slice(j,j+8));
                assert.deepEqual(Array.from(start.slice(j+4,j+7)), a.origin);
                for (let i=0; i<3; ++i) assert.ok(Math.abs(start[j+i]-before[j+i]) < .002);
                assert.ok(Math.cos(start[j+3]-before[j+3]) > .999);
            }
        """
        subprocess.run(['node', '--input-type=module', '-e', js, player.as_uri()],
                       input=json.dumps(build_traffic(example())), text=True, check=True)

    def test_packed_vertex_ids(self):
        self.assertEqual(flow_attribute(6, [(2, 3, 6)]), [0, 0, 0, 2, 2, 2])
        self.assertEqual(flow_attribute(4, [(1, 0, 4)], [0, 1, 2, 2, 1, 3]), [1]*4)
        for ranges in ([(1, 1, 3)], [(1, 0, 3), (2, 2, 3)], [(0, 0, 3)], [(1, 0, 7)]):
            with self.assertRaises(ValueError):
                flow_attribute(6, ranges)

    def test_glb_preserves_actor_boundaries_when_welding(self):
        # Same coordinates, normals and UVs, but one static and two moving bodies.
        mesh = Mesh()
        for _ in range(3):
            mesh.box((0, 1, 0), (1, 2, 4))
        face = Mesh().face((0, 0, 0), (2, 0, 0), (0, 2, 0))
        parts = {'bodies': (mesh, '#112233'), 'window': (face, '#abcdee'), 'wall': (face, '#eeeeee')}
        ranges = {'bodies': [(1, 36, 72), (2, 72, 108)], 'window': [(1, 0, 3)]}
        image = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l'
                                 'EQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        for textures in (None, {'bodies': ([(0, 1)]*108, image)}):
            raw = glb_bytes('street', parts, textures=textures, flow_ranges=ranges)
            doc, views, reason = read(raw)
            self.assertFalse(reason)
            body, window, wall = [m['primitives'][0] for m in doc['meshes']]

            def values(index, fmt):
                accessor = doc['accessors'][index]
                return list(struct.iter_unpack(fmt, views[accessor['bufferView']]))

            attributes = body['attributes']
            slots = doc['accessors'][attributes['_FLOW']]
            self.assertEqual((slots['type'], slots['componentType'], slots['count']), ('SCALAR', 5126, 72))
            self.assertEqual(doc['accessors'][attributes['POSITION']]['count'], slots['count'])
            ids = [i for i, in values(attributes['_FLOW'], '<f')]
            self.assertEqual([ids[i] for i, in values(body['indices'], '<B')], [0]*36+[1]*36+[2]*36)
            if textures:
                self.assertEqual(values(attributes['TEXCOORD_0'], '<2f'), [(0, 1)]*72)
            self.assertNotIn('indices', window)
            self.assertEqual(values(window['attributes']['_FLOW'], '<f'), [(1,)]*3)
            self.assertNotIn('_FLOW', wall['attributes'])
        self.assertEqual(glb_bytes('street', parts), glb_bytes('street', parts, flow_ranges={}))
        for bad in ({'other': [(1, 0, 3)]}, {'bodies': [(1, 0, 2)]}, {'bodies': []}, {'bodies': [1]}):
            with self.assertRaises(ValueError):
                glb_bytes('street', parts, flow_ranges=bad)

    def test_invalid_routes(self):
        for invalid in (dict(speed=0), dict(lane=-1), dict(speed=math.inf),
                        dict(points=[[0, 0, 0], [0, 1, 0]]),
                        dict(points=[[0, 1, 0], [5, 9, 0]]),
                        dict(points=[[0, 0, 0], [1, 0, 0], [1, 0, 1]])):
            recipe = example()
            recipe['paths'][0].update(invalid)
            with self.assertRaises(ValueError):
                build_traffic(recipe)
        for invalid in (dict(path=1), dict(id=1), dict(yaw=math.nan), dict(offset=0)):
            recipe = example()
            recipe['actors'][1].update(invalid)
            with self.assertRaises(ValueError):
                build_traffic(recipe)


if __name__ == '__main__':
    unittest.main()
