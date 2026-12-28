# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from city_compare import compare
from preview_versions import file_hash


class CityCompare(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / '核对' / '双屏.html'
        self.a = self.edition('v1', 0, 27)
        self.b = self.edition('v2', 6, 44)

    def edition(self, version, first, last, city='10', fps=24, filename='影 #1.mp4', *,
                legacy=False, source_frames=None):
        folder = self.root / version
        (folder / 'media').mkdir(parents=True)
        shots = [
            dict(first=first, last=last, kind='video', roam=True, label='桥</script><script>unsafe',
                 file=filename, cycles={'samples': 8}),
            dict(first=last, last=60, kind='image', file='image.png'),
        ]
        if source_frames is not None:
            shots[0]['sourceFrames'] = source_frames
        props = dict(title='测试', map={'currentId': city}, fps=fps, shots=shots)
        if legacy:
            props.pop('map')
            props.update(city=city, map_mode='3d')
            shots[0].pop('roam')
            shots[0].update(orbit='bridge')
            shots.append(dict(first=60, last=80, kind='video', id='atlas', file=filename))
        (folder / 'timeline.js').write_text('window.viSayPreview = ' + json.dumps({'props': props}) + ';\n')
        (folder / 'media/影 #1.mp4').write_bytes(b'clip')
        (folder / 'media/narration.wav').write_bytes(b'voice')
        (folder / '城市全景.html').write_text('<title>三维漫游</title>')
        hashes = {p.relative_to(folder).as_posix(): file_hash(p) for p in folder.rglob('*') if p.is_file()}
        (folder / 'city-edition.json').write_text(json.dumps(dict(hashes=hashes)))
        return folder

    def generate(self, frames=None, *, pairs=None):
        raw = compare(self.a, self.b, self.target, frames, pairs=pairs).read_text()
        self.assertNotIn('</script><script>unsafe', raw)
        return json.loads(raw.split('id="comparison">')[1].split('</script>')[0])

    def test_intersection_and_quoted_paths(self):
        doc = self.generate([7, 13])
        self.assertTrue(doc['sameNarration'])
        self.assertEqual(len(doc['cuts']), 1)
        cut = doc['cuts'][0]
        self.assertEqual((cut['frame'], cut['start'], cut['end']), (7, 6, 27))
        self.assertEqual((cut['before']['first'], cut['after']['first']), (0, 6))
        self.assertEqual(cut['before']['url'], '../v1/media/%E5%BD%B1%20%231.mp4')
        self.assertEqual(cut['after']['tour'], '../v2/%E5%9F%8E%E5%B8%82%E5%85%A8%E6%99%AF.html')
        self.assertEqual(cut['label'], '桥</script><script>unsafe')
        with self.assertRaises(FileExistsError):
            self.generate()

    def test_first_suggested_cycle_midpoint(self):
        self.assertEqual(self.generate()['cuts'][0]['frame'], 25)

    def test_unrelated_or_non_video_or_bad_frame(self):
        for other in (self.edition('v3', 6, 44, city='11'),
                      self.edition('v4', 6, 44, fps=25), self.a, self.root / 'latest'):
            with self.assertRaises(ValueError):
                compare(self.a, other, self.target)
        for frame in (-1, 0, 5, 27, 45, 65, 12.5, True):
            with self.assertRaises(ValueError):
                self.generate([frame])
        for name in (self.b / 'embedded.html', self.a / 'media/view.html', self.root / 'viewer.txt'):
            with self.assertRaises(ValueError):
                compare(self.a, self.b, name)

    def test_corruption_or_external_path(self):
        for path in ('timeline.js', 'media/影 #1.mp4'):
            file = self.b / path
            saved = file.read_bytes()
            file.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, '版本清单'):
                self.generate()
            file.write_bytes(saved)
        with self.assertRaisesRegex(ValueError, '路径无效'):
            compare(self.a, self.edition('v5', 6, 44, filename='../影 #1.mp4'), self.target)

    def test_never_follow_broken_output_link(self):
        self.target.parent.mkdir()
        self.target.symlink_to(self.root / 'elsewhere.html')
        with self.assertRaises(FileExistsError):
            self.generate()
        self.assertFalse((self.root / 'elsewhere.html').exists())

    def pairs(self, entries):
        path = self.root / 'pairs.json'
        path.write_text(json.dumps(entries))
        return path

    def play(self, doc, value):
        # Exercise the actual embedded viewer with controlled media clocks.
        js = self.target.read_text().split('<script>')[-1].split('</script>')[0]
        harness = """
        const {doc, js, value} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        const stub = () => ({
          readyState: 1, append() {}, addEventListener() {}, setAttribute() {},
          parentElement: {}, load() { this.onloadedmetadata() }, pause() {}, play() {}
        });
        const nodes = {comparison: {textContent: JSON.stringify(doc)}}, lists = {};
        const document = {
          getElementById: k => nodes[k] ??= stub(),
          querySelectorAll: k => lists[k] ??= [stub(), stub()],
          querySelector: stub, addEventListener() {}, createElement: stub, createTextNode: stub
        };
        const requestAnimationFrame = () => 1, cancelAnimationFrame = () => {};
        eval(js + `\n(async () => {
          jump(value);
          const times = videos.map(v => v.currentTime);
          const links = tours.map(link => link.href);
          jump(cut.end-1);
          const last = videos.map(v => v.currentTime);
          jump(value);
          await start();
          const rates = videos.map(v => v.playbackRate);
          videos.forEach(v => v.currentTime += 3 * v.playbackRate / fps);
          tick(token);
          console.log(JSON.stringify({times, links, last, rates, frame}));
        })()`);
        """
        return json.loads(subprocess.check_output(['node', '-e', harness], text=True,
                          input=json.dumps(dict(doc=doc, js=js, value=value))))

    def test_retimed_source_scrub_play_and_resume_on_repeated_frame(self):
        self.b = self.edition('v3', 6, 44, source_frames=19)
        doc = self.generate([11])
        state = self.play(doc, 11)
        self.assertEqual(state['rates'], [1, .5])
        self.assertEqual(state['frame'], 14)
        self.assertEqual([int(t*24) for t in state['times']], [11, 2])
        self.assertEqual([int(t*24) for t in state['last']], [26, 10])

    def test_cross_city_archive_pairs_sync_distinct_frame_rates_and_source_lengths(self):
        self.a = self.edition('earlier/v2/三维漫游', 85, 110, '甲地', fps=25, legacy=True)
        self.b = self.edition('now/v2/三维漫游', 10, 59, '乙地', source_frames=42)
        with self.assertRaises(ValueError):
            self.generate()
        self.a = self.a.parent
        doc = self.generate(pairs=self.pairs([dict(label='桥梁', reference=0, current=0)]))
        self.assertTrue(doc['paired'])
        self.assertFalse(doc['sameNarration'])
        self.assertEqual(doc['versions'], ['甲地 v2', '乙地 v2'])
        self.assertEqual(doc['cuts'][0]['label'], '桥梁')
        state = self.play(doc, 34)
        self.assertEqual(state['rates'], [24/49, 42/49])
        self.assertEqual(state['frame'], 37)
        self.assertEqual([t.split('?')[-1] for t in state['links']], ['frame=97', 'frame=34'])
        self.assertEqual([int(t*f) for t, f in zip(state['times'], (25, 24))], [12, 20])
        self.assertEqual([int(t*f) for t, f in zip(state['last'], (25, 24))], [24, 41])

    def test_pairs_reject_invalid_selection_opening_images_and_unsealed_inputs(self):
        self.a = self.edition('earlier/v1/三维漫游', 0, 26, '甲地', legacy=True)
        pair = dict(label='桥梁', reference=0, current=0)
        for entries in ([], {}, [None], [dict(pair, label=' ')], [dict(pair, reference=True)],
                        [dict(pair, reference=-1)], [dict(pair, reference=2)], [dict(pair, current=1)]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.generate(pairs=self.pairs(entries))
        path = self.pairs([pair])
        with self.assertRaisesRegex(ValueError, '--frames'):
            self.generate([8], pairs=path)
        with self.assertRaisesRegex(ValueError, '路径'):
            compare(self.a, self.b, self.a.parent / 'viewer.html', pairs=path)
        for directory in (self.a, self.b):
            clip = directory / 'media/影 #1.mp4'
            saved = clip.read_bytes()
            clip.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, '版本清单'):
                self.generate(pairs=path)
            clip.write_bytes(saved)
        with self.assertRaisesRegex(ValueError, 'sourceFrames'):
            compare(self.a, self.edition('v4', 10, 59, source_frames=False), self.target, pairs=path)

    def test_outside_symlink_rejected_even_if_hash_matches_and_shared_pool_allowed(self):
        clip = self.b / 'media/影 #1.mp4'
        external = self.root / 'external.mp4'
        clip.rename(external)
        clip.symlink_to(external)
        with self.assertRaisesRegex(ValueError, '路径无效'):
            self.generate()
        shared = self.root / '共享资源/影 #1.mp4'
        shared.parent.mkdir()
        external.rename(shared)
        clip.unlink()
        clip.symlink_to(shared)
        self.assertEqual(self.generate()['cuts'][0]['frame'], 25)


if __name__ == '__main__':
    unittest.main()
