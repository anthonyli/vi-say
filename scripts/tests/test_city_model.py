# SPDX-License-Identifier: Apache-2.0
"""Every registered landmark must work from a fresh project, in both shot sizes."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
import numpy as np

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from city_hall import Hall, hall_meshes
from city_live_glb import read, optimize
from city_model import MODELS, build, example
from city_panel import Panel, panel_meshes
from city_roam import read_glb, street_models
from city_scale import measure


class CityModel(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_every_example_exports_both_distances_with_same_scale(self):
        for kind in MODELS:
            with self.subTest(kind=kind):
                spec = json.loads(json.dumps(example(kind)))
                street, close = self.root / f'{kind}.glb', self.root / f'{kind}-close.glb'
                low = build(spec, street)
                high = build(spec, close, detail='close')
                self.assertLess(low['bytes'], high['bytes'])
                self.assertLess(low['triangles'], high['triangles'])
                self.assertEqual(low['height_m'], high['height_m'])
                for f, stats in [(street, low), (close, high)]:
                    glb = read_glb(f)
                    self.assertEqual(stats['bytes'], f.stat().st_size)
                    measured = measure(f, glb, dict(node='Landmark', height_m=low['height_m'], tolerance_m=.0001))
                    self.assertEqual(measured['measured_m'], low['height_m'])
                    self.assertFalse(any('uri' in buf for buf in glb['buffers']))
                self.assertEqual(set(spec['colors']), {m['name'] for m in read_glb(close)['materials']})

    def test_hall_uses_the_same_bays_and_base_for_close_and_street(self):
        for spec in (Hall(12, 8, 5, 2.1), Hall(5, 5, 4, 1.5, bays=1),
                     Hall(9, 14, 3.6, 1.6, side_bays=4)):
            street = hall_meshes(spec, detail=False)
            close = hall_meshes(spec)
            self.assertNotIn('Tiles', street)
            self.assertIn('Tiles', close)
            for key in ('Plinth', 'Plaster', 'Doors', 'Windows'):
                self.assertEqual(street[key].positions, close[key].positions)
            for parts in (street, close):
                self.assertEqual(min(p[1] for p in parts['Plinth'].positions), 0)
                feet = {p for p in parts['Columns'].positions if p[1] == .48}
                x, z = spec.width/2-spec.overhang, spec.depth/2-spec.overhang
                for i in range(spec.bays+1):
                    for sign in (-1, 1):
                        centre = (-x+i*(2*x/spec.bays), .48, sign*z)
                        self.assertTrue(any(abs(a-centre[0]) < 1e-6 and b==centre[2] for a, _, b in feet))
                self.assertGreater(min(p[2] for p in parts['Doors'].positions), 0)
                self.assertEqual(max(p[1] for p in parts['Roof'].positions), spec.eave + spec.rise)

    def test_cli_outside_repo_and_scaled_street_registration(self):
        cli = [sys.executable, '-B', str(SCRIPTS/'production.py'), 'city-model']
        def run(*args):
            return json.loads(subprocess.check_output([*cli, *args], cwd=self.root))
        spec = run('--example', 'hip_hall')
        spec['dimensions'].update(width=15, depth=9, bays=5)
        spec['colors']['Columns'] = '#ffffff'
        recipe = self.root / '厅.json'
        recipe.write_text(json.dumps(spec))
        path = self.root / 'models' / 'hall.glb'
        stats = run(recipe, '--output', path)
        self.assertEqual(stats['height_m'], 7.28)
        materials = {m['name']: m for m in read_glb(path)['materials']}
        self.assertEqual(materials['Columns']['pbrMetallicRoughness']['baseColorFactor'], [1, 1, 1, 1])
        site = dict(model='models/hall.glb', label='示意', credit='测试', xz=[20,20], scale=.2,
                    height_check=dict(node='Landmark', height_m=7.28))
        assets = {}
        result = street_models(dict(street_models=[site]), self.root,
                               dict(w=100, h=100, metresPerUnit=5), assets)
        self.assertEqual(result[0]['height_check']['measured_m'], 7.28)
        self.assertIn(path, assets)
        self.assertLess(stats['bytes'], 250_000)

    def test_closed_panel_has_one_print_face_and_no_backing_lid(self):
        for upright in (True, False):
            for close in (True, False):
                parts = panel_meshes(Panel(upright=upright), detail=close)
                links = Counter()
                axis, level = (2, .006) if upright else (1, .012)
                for name, part in parts.items():
                    for j in range(0, len(part.positions), 3):
                        a, b, c = tri = part.positions[j:j+3]
                        for edge in [(a, b), (b, c), (c, a)]:
                            links[edge] += 1
                        if len({p[axis] for p in tri}) == 1:
                            self.assertEqual(name, 'Print' if a[axis] == level else 'Back')
                            self.assertEqual(part.normals[j][axis], 1 if name == 'Print' else -1)
                self.assertEqual(len(parts['Print'].positions), 6)
                self.assertTrue(all(n == links[b, a] == 1 for (a, b), n in links.items()))

    def test_panel_artwork_embedded_and_legible_after_live_pack(self):
        src = self.root / 'input'
        src.mkdir()
        for upright, ext, mime in [(False, 'png', 'image/png'), (True, 'jpg', 'image/jpeg')]:
            image = src / ('page.' + ext)
            Image.new('RGB', (20, 26), '#336699').save(image)
            spec = example('printed_panel')
            spec['dimensions']['upright'] = upright
            spec['artwork'] = image.name
            recipe = src / 'panel.json'
            recipe.write_text(json.dumps(spec))
            output = self.root / f'{ext}.glb'
            cmd = [sys.executable, '-B', str(SCRIPTS/'production.py'), 'city-model',
                   str(recipe), '--detail', 'close', '--output', str(output)]
            subprocess.check_output(cmd, cwd=self.root)
            raw = output.read_bytes()
            for encoded in (raw, optimize(raw)[0]):
                doc, buffers, reason = read(encoded)
                self.assertFalse(reason)
                prim = doc['meshes'][0]['primitives'][0]
                mat = doc['materials'][prim['material']]['pbrMetallicRoughness']
                pic = doc['images'][doc['textures'][mat['baseColorTexture']['index']]['source']]
                self.assertEqual(pic['mimeType'], mime)
                self.assertEqual(buffers[pic['bufferView']], image.read_bytes())
                self.assertNotIn('target', doc['bufferViews'][pic['bufferView']])

                def attr(key):
                    acc = doc['accessors'][prim['attributes'][key]]
                    buf = buffers[acc['bufferView']]
                    if acc['componentType'] == 5123:
                        return np.frombuffer(buf, '<u2').reshape(acc['count'], -1) / 65535
                    return np.frombuffer(buf, '<f4').reshape(acc['count'], -1)

                pos, uv = attr('POSITION'), attr('TEXCOORD_0')
                np.testing.assert_allclose(uv[:, 0], (pos[:, 0] > 0))
                np.testing.assert_allclose(uv[:, 1], pos[:, 1] < .13 if upright else pos[:, 2] > 0)

    def test_invalid_panel_writes_nothing(self):
        dest = self.root/'broken.glb'
        spec = example('printed_panel')
        (self.root/'bad.png').write_bytes(b'not an image')
        invalid = [dict(spec, dimensions=patch) for patch in
                   [dict(upright=1), dict(thickness=0), dict(width=True), dict(height=-1)]]
        invalid.extend([dict(spec, artwork='bad.png'), dict(spec, artwork=False),
                        dict(example('hip_hall'), artwork='bad.png')])
        for bad in invalid:
            with self.assertRaises(ValueError):
                build(bad, dest, base=self.root)
        self.assertFalse(dest.exists())

    def test_bad_inputs_and_existing_file(self):
        spec = example('hip_hall')
        path = self.root/'new.glb'
        for patch in [dict(bays=2), dict(bays=True), dict(side_bays=0), dict(width=2), dict(depth='9'),
                      dict(eave=1), dict(overhang=float('nan')), dict(private_path='bad')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build(dict(spec, dimensions={**spec['dimensions'], **patch}), path)
        for bad in [{}, dict(spec, kind='other'), dict(spec, colors={'Tiles':'blue'}),
                    dict(spec, colors={'Roof2':'#000000'}), dict(spec, unknown=1)]:
            with self.assertRaises(ValueError):
                build(bad, path)
        self.assertFalse(path.exists())
        path.write_bytes(b'kept')
        with self.assertRaises(FileExistsError):
            build(spec, path)
        self.assertEqual(path.read_bytes(), b'kept')
