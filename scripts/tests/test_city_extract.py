# SPDX-License-Identifier: Apache-2.0
"""Restore only edition assets, including split, shared and uncompressed ranges."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_roam import tetrahedron
from city_extract import extract
from city_live import assemble
from city_live_assets import Store


class TestExtract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.page = self.root / 'index.html'
        self.dest = self.root / 'models'
        self.script = self.root / 'app.js'
        self.script.write_text('throw Error("Never run the player")')
        self.store = Store(self.root / 'data')
        self.store.add('audio', b'audio input')
        self.path = self.root / 'toy.glb'
        tetrahedron(self.path, 1.8)
        self.store.models({'street.glb': self.path})
        shot = dict(model='detail-a.glb', label='茶壶', credit='示意', poses=[[1,2,3,4,5,6]])
        self.doc = dict(title='取回', shots=[shot, dict(shot, label='把手')])

    def pack(self):
        assemble(self.store, self.doc, self.script, self.page)

    def test_restore_shared_and_raw_ranges_preserving_poses(self):
        raw = self.path.read_bytes()
        i = self.store.store(raw[50:120], raw=True)
        j = self.store.store(raw[150:160])
        rest = self.store.store(raw[:50] + raw[120:150] + raw[160:])
        for key in ('detail-a.glb', 'detail-b.glb'):
            self.store.index[key] = dict(size=len(raw), block=rest, join=[[50, i], [150, j]])
        self.doc['live'] = dict(traffic=dict(maxId=1, actors=[dict(id=1,path=0,origin=[0,0,0],yaw=0,offset=0)],
                                             paths=[dict(duration=1, knots=[[0]*7, [1]+[0]*6])]))
        self.pack()
        self.assertEqual(extract(self.page, self.dest)['files'], 3)
        data = json.loads((self.dest/'模型索引.json').read_text())
        self.assertEqual(data['scene'], 'street.glb')
        self.assertEqual(len(data['views']['detail-a']), 2)
        self.assertEqual(data['models']['detail-a']['poses'], self.doc['shots'][0]['poses'])
        self.assertEqual(data['models']['detail-a']['rights'], 'unverified')
        self.assertEqual(json.loads((self.dest/data['traffic']).read_text()), self.doc['live']['traffic'])
        for name in data['files']:
            self.assertEqual((self.dest/name).read_bytes(), raw)
        self.assertFalse((self.dest/'audio').exists())
        with self.assertRaises(FileExistsError):
            extract(self.page, self.dest)

    def test_no_traversal_partial_results_or_external_dependencies(self):
        for name in ('../escape.glb', 'broken.glb'):
            self.store.add(name, b'bad')
            self.pack()
            with self.assertRaises(ValueError):
                extract(self.page, self.dest)
            self.assertFalse(self.dest.exists())
            self.assertFalse((self.root/'escape.glb').exists())
            del self.store.index[name]
        self.page.write_text('<a href="v1/index.html">入口</a>')
        with self.assertRaisesRegex(ValueError, '单文件'):
            extract(self.page, self.dest)

    def test_missing_corrupt_and_overlarge_blocks_are_rejected(self):
        row = self.store.index['street.glb']
        for bad in (dict(block=-1), dict(block=9000), dict(size=1), dict(size=2**33),
                    dict(join=[[-1, 0]]), dict(join=[[100, 0]])):
            self.store.index['street.glb'] = dict(row, **bad)
            self.pack()
            with self.assertRaises(ValueError):
                extract(self.page, self.dest)
            self.assertFalse(self.dest.exists())
        self.store.index['street.glb'] = row
        self.pack()
        self.page.write_bytes(self.page.read_bytes().replace(b'id="part-1">', b'id="part-1">!'))
        with self.assertRaises(ValueError):
            extract(self.page, self.dest)
        self.assertFalse(self.dest.exists())
