# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import concurrent.futures
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from preview_versions import migrate_media, publish
from pronunciation import prepare
from city_editorial import check_opening_invitation, script_coverage


class PreviewVersions(unittest.TestCase):
    def test_custom_city_preview_layout_and_late_documents(self):
        cli = [sys.executable, str(Path(__file__).resolve().parents[1] / 'production.py')]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / '泉州' / '有声前审'
            ready = base / 'build'
            (ready / 'media').mkdir(parents=True)
            (ready / 'media' / 'frame.jpg').write_bytes(b'city photo')
            (ready / 'index.html').write_text('<img src="media/frame.jpg">')
            (ready / '地名逐句试听.html').write_text('泉州')
            (ready / 'timeline.js').write_text('const duration = 2')
            publish_city = [*cli, 'publish-preview', str(ready), '--city', '--output-dir', str(root)]
            subprocess.run(publish_city, check=True, capture_output=True)
            files = root / '配套文件'
            audition = files / '播放与试听' / '地名逐句试听.html'
            self.assertIn('../../latest/', audition.read_text())
            self.assertIn('latest/index.html', (root / 'index.html').read_text())
            self.assertTrue((root / '分享包').is_dir())
            self.assertTrue((files / '技术文件' / 'timeline.js').samefile(root / 'v1' / 'timeline.js'))

            documents = {'口播稿.md': '字幕与文稿', '前审说明.txt': '资料与核对'}
            for name in documents:
                (root / 'v1' / name).write_text(name)
            subprocess.run([*cli, 'organize-city-preview', str(root)], check=True, capture_output=True)
            for name, category in documents.items():
                self.assertTrue((files / category / name).samefile(root / 'v1' / name))
                self.assertFalse((root / name).exists())
            (ready / '地名逐句试听.html').unlink()
            subprocess.run(publish_city, check=True, capture_output=True)
            self.assertTrue((root / 'v2/media').samefile(root / '共享资源'))
            self.assertTrue((root / 'v1/media').samefile(root / 'v2/media'))
            self.assertFalse(audition.exists())
            self.assertTrue((root / 'v1' / '地名逐句试听.html').is_file())

    def test_parallel_publication_and_independent_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ready=root/'build'
            ready.mkdir()
            (ready/'index.html').write_text('<img src="image.png">')
            (ready/'image.png').write_bytes(b'preview graphic')
            project=root/'reviews'
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                versions=list(pool.map(lambda _:publish(ready,project).parent,range(3)))
            self.assertEqual({v.name for v in versions},{'v1','v2','v3'})
            inode=(versions[0]/'image.png').stat().st_ino
            self.assertTrue(all((v/'image.png').stat().st_ino==inode for v in versions))
            self.assertNotEqual(inode,(ready/'image.png').stat().st_ino)
            (ready/'image.png').write_bytes(b'new image')
            new=publish(ready,project).parent
            self.assertEqual(new.name,'v4')
            self.assertNotEqual((new/'image.png').stat().st_ino,inode)
            shutil.rmtree(new)
            self.assertEqual(publish(ready,project).parent.name,'v5')
            copy=Path(shutil.copytree(versions[0],root/'offline'))
            shutil.rmtree(project)
            self.assertEqual((copy/'image.png').read_bytes(),b'preview graphic')

    def test_one_shared_media_directory_and_pinned_name_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            ready = base / 'build'
            media = ready / 'media'
            media.mkdir(parents=True)
            root = base / 'reviews'
            (ready / 'index.html').write_text('<img src="media/frame.jpg">')
            (media / 'frame.jpg').write_bytes(b'first')
            (media / 'voice.wav').write_bytes(b'same')
            first = publish(ready, root).parent
            # Exercise the layout written by the old publisher and a retry.
            (first / 'media').unlink()
            shutil.copytree(media, first / 'media')
            migrate_media(root)
            migrate_media(root)
            (media / 'new.jpg').write_bytes(b'new')
            second = publish(ready, root).parent
            self.assertTrue((first / 'media').is_symlink())
            self.assertEqual((first / 'media').resolve(), (second / 'media').resolve())
            self.assertEqual((second / 'media').resolve(), root / '共享资源')
            (media / 'frame.jpg').write_bytes(b'updated')
            third = publish(ready, root).parent
            self.assertEqual((first / 'media/frame.jpg').read_bytes(), b'first')
            self.assertEqual((third / 'media/frame.jpg').read_bytes(), b'updated')
            self.assertTrue((third / 'media/voice.wav').samefile(first / 'media/voice.wav'))
            self.assertTrue((third / 'media/frame.jpg').resolve().is_relative_to(root / '共享资源'))

    def test_years_and_episode_constraints(self):
        result=prepare('二〇一四年与2024年。',{})
        self.assertEqual(result['spoken_text'],'二零一四年与二零二四年。')
        self.assertIn('二零一四年',result['sample_text'])
        rows=[{'text':'这位朋友想做三维。'}]
        plan={'scope':'excerpt','opening_mentions':['三维'],'forbidden_mentions':['本期隐去姓名']}
        check_opening_invitation(plan,[rows[0]['text']])
        with self.assertRaisesRegex(ValueError,'开场'):check_opening_invitation(plan,['这位朋友的家乡。'])
        with self.assertRaisesRegex(ValueError,'禁用'):script_coverage(plan,[{'text':'本期隐去姓名'}],{})
