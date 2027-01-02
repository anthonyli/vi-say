# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import concurrent.futures
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from preview_versions import migrate_media, publish, share_city_version
from pronunciation import prepare
from city_editorial import check_opening_invitation, script_coverage


class PreviewVersions(unittest.TestCase):
    def test_live_shortcuts_change_with_the_player_and_preserve_local_pages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'preview'
            build = Path(temp)/'release'
            build.mkdir()
            (build/'index.html').write_text('offline page')
            (build/'城市全景.html').write_text('legacy view')
            publish(build,root,city=True)
            folder=root/'配套文件/播放与试听'
            tour, region=folder/'城市全景.html',folder/'全市地图.html'
            previous=tour.read_text()
            self.assertNotIn('#overview',previous)
            (build/'城市全景.html').unlink()
            report=build/'城市前审核对.json'
            report.write_text(json.dumps({'mode':'realtime-html'}))
            publish(build,root,city=True)
            self.assertIn('../../latest/index.html#overview',tour.read_text())
            self.assertIn('../../latest/index.html#city',region.read_text())
            self.assertFalse((root/'v2/城市全景.html').exists())
            self.assertFalse((root/'v2/media').exists())
            report.unlink()
            (build/'城市全景.html').write_text('next legacy view')
            publish(build,root,city=True)
            self.assertEqual(tour.read_text(),previous)
            self.assertFalse(region.exists())
            tour.write_text('local notes')
            report.write_text(json.dumps({'mode':'realtime-html'}))
            publish(build,root,city=True)
            self.assertEqual(tour.read_text(),'local notes')

    def test_disposable_city_stage_hands_off_only_private_rendered_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base/'前审'
            stage = base/'.city-review-test'/'review'
            (stage/'media').mkdir(parents=True)
            (stage/'index.html').write_text('First')
            (stage/'city-edition.json').write_text('{}')
            clip = stage/'media'/'bridge.mp4'
            clip.write_bytes(b'generated')
            inode = clip.stat().st_ino
            source = base/'editable.glb'
            source.write_bytes(b'model')
            (stage/'media'/'model.glb').hardlink_to(source)
            first = publish(stage, root, disposable_city_stage=True).parent
            self.assertFalse(clip.exists())
            self.assertEqual((first/'media'/'bridge.mp4').stat().st_ino, inode)
            self.assertFalse(source.samefile(first/'media'/'model.glb'))
            self.assertEqual((first/'media'/'bridge.mp4').stat().st_mode & 0o222, 0)
            source.write_bytes(b'revised')
            self.assertEqual((first/'media'/'model.glb').read_bytes(), b'model')
            (stage/'index.html').write_text('Next')
            (stage/'city-edition.json').write_text('{}')
            clip.write_bytes(b'generated')
            second = publish(stage, root, disposable_city_stage=True).parent
            self.assertTrue((first/'media'/'bridge.mp4').samefile(second/'media'/'bridge.mp4'))
            self.assertEqual((second/'media'/'model.glb').read_bytes(), b'revised')

    def test_disposable_option_rejects_an_authored_preview_or_unsealed_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            for folder in ['authored', '.city-review-unfinished']:
                stage = base/folder/'review'
                stage.mkdir(parents=True)
                (stage/'index.html').write_text('original')
                if folder == 'authored':
                    (stage/'city-edition.json').write_text('{}')
                with self.assertRaisesRegex(ValueError, 'disposable'):
                    publish(stage, base/'preview', disposable_city_stage=True)
                self.assertEqual((stage/'index.html').read_text(), 'original')

    def test_city_share_uses_selected_manifest_after_media_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'前审'
            ready=Path(temp)/'stage'
            (ready/'media').mkdir(parents=True)
            (ready/'index.html').write_text('<img src="media/photo.jpg">')
            photo=ready/'media/photo.jpg'
            photo.write_bytes(b'original')
            first=publish(ready,root,city=True).parent
            photo.write_bytes(b'revised')
            (ready/'media/extra.jpg').write_bytes(b'new version only')
            second=publish(ready,root,city=True).parent
            for version,expected in [(first,b'original'),(second,b'revised')]:
                archive=share_city_version(version,root/'分享包'/(version.name+'.zip'))
                with zipfile.ZipFile(archive) as bundle:
                    self.assertEqual(bundle.read('media/photo.jpg'),expected)
                    self.assertEqual('media/extra.jpg' in bundle.namelist(),version==second)

    def test_city_share_limits_late_documents_to_the_selected_version(self):
        with tempfile.TemporaryDirectory() as temp:
            root, ready = Path(temp)/'前审', Path(temp)/'stage'
            ready.mkdir()
            (ready/'index.html').write_text('v1')
            first = publish(ready, root, city=True).parent
            (ready/'index.html').write_text('v2')
            (ready/'口播稿.md').write_text('new draft')
            second = publish(ready, root, city=True).parent
            doc, output = first/'口播稿.md', root/'分享包/v1.zip'
            doc.symlink_to(second/doc.name)
            with self.assertRaisesRegex(ValueError, '口播稿.md'):
                share_city_version(first, output)
            self.assertFalse(output.exists())
            doc.unlink()
            nested = first/'附件'/doc.name
            nested.parent.mkdir()
            nested.symlink_to(second/doc.name)
            with self.assertRaisesRegex(ValueError, '附件/口播稿.md'):
                share_city_version(first, output)
            nested.unlink()
            doc.write_text('reviewed draft')
            with zipfile.ZipFile(share_city_version(first, output)) as bundle:
                self.assertEqual(bundle.read(doc.name), b'reviewed draft')
                self.assertEqual(bundle.read('index.html'), b'v1')

    def test_city_share_requires_pinned_media_in_the_actual_pool(self):
        with tempfile.TemporaryDirectory() as temp:
            root, ready = Path(temp)/'前审', Path(temp)/'stage'
            (ready/'media').mkdir(parents=True)
            (ready/'index.html').write_text('v1')
            (ready/'media/clip.mp4').write_bytes(b'clip')
            first = publish(ready, root, city=True).parent
            output = root/'分享包/v1.zip'
            other = root/'v2/media'
            shutil.copytree(ready/'media', other)
            (first/'media').unlink()
            (first/'media').symlink_to(other)
            with self.assertRaisesRegex(ValueError, 'clip.mp4'):
                share_city_version(first, output)
            (first/'media').unlink()
            (first/'media').symlink_to(root/'共享资源')
            manifest = first/'delivery.json'
            doc = json.loads(manifest.read_text())
            for digest in ('', '0'*64):
                doc['artifacts']['preview_media/clip.mp4']['sha256'] = digest
                manifest.write_text(json.dumps(doc))
                with self.subTest(digest=digest), self.assertRaisesRegex(ValueError, 'clip.mp4'):
                    share_city_version(first, output)
            self.assertFalse(output.exists())

    def test_custom_recording_page_cannot_replace_standard_preview_by_default(self):
        cli = [sys.executable, str(Path(__file__).resolve().parents[1] / 'production.py'), 'publish-preview']
        with tempfile.TemporaryDirectory() as temp:
            ready = Path(temp) / 'staging'
            root = Path(temp) / 'reviews'
            ready.mkdir()
            (ready / 'index.html').write_text('<video controls></video>')
            cmd = [*cli, str(ready), '--output-dir', str(root)]
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertFalse(root.exists())
            subprocess.run([*cmd, '--custom-layout'], capture_output=True, check=True)
            template = Path(__file__).resolve().parents[2] / 'assets/remotion/review-player.html'
            shutil.copyfile(template, ready / 'index.html')
            (ready / 'timeline.js').write_text('window.viSayPreview = {};')
            (ready / 'player.js').write_text('document.body.replaceChildren()')
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertTrue((root / 'latest').samefile(root / 'v1'))

    def test_preview_snapshot_promotes_to_a_full_delivery(self):
        from check_delivery import check
        from revise_delivery import create
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            ready = base / 'ready'
            ready.mkdir()
            (ready / 'index.html').write_text('<main></main>')
            (ready / 'player.js').write_text('first()')
            (ready / 'media').mkdir()
            narration = ready / 'media/narration.wav'
            narration.write_bytes(b'first mix')
            first = publish(ready, base / 'reviews').parent
            (ready / 'player.js').write_text('second()')
            narration.write_bytes(b'revised mix')
            second = publish(ready, base / 'reviews').parent
            self.assertNotEqual((first / 'delivery.json').read_bytes(), (second / 'delivery.json').read_bytes())
            self.assertTrue(check(first / 'delivery.json')['complete'])
            release = base / 'release.json'
            create(first / 'delivery.json', release, [], '生成海报和视频', promote=True)
            bindings = json.loads(release.read_text())['artifacts']
            self.assertEqual(bindings['player']['path'], str(first / 'player.js'))
            self.assertEqual(Path(bindings['preview_media/narration.wav']['path']).read_bytes(), b'first mix')
            self.assertIn('publishing_copy: missing artifact', check(release)['errors'])
            authored = '{"schema_version":1,"profile":"html_preview","artifacts":{}}'
            (ready / 'delivery.json').write_text(authored)
            third = publish(ready, base / 'reviews').parent
            self.assertEqual((third / 'delivery.json').read_text(), authored)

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
