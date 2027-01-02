# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import archive_project as archive


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.put('outputs/demo/final.mp4', b'finished video')
        self.put('outputs/demo/copy.txt', b'publication copy')
        self.put('work/demo/qa/check.json', b'process report')
        self.put('private/models/existing.bin', b'private model')
        self.spec = {
            'schema':1,'project':'demo','date':'2026-11-05','summary':'User accepted; not yet published.',
            'sources':['work/demo','outputs/demo'],
            'files':[{'source':'outputs/demo/final.mp4','to':'video/final.mp4','kind':'video'},
                     {'source':'outputs/demo/copy.txt','to':'copy.txt','kind':'copy'}],
            'resources':[], 'discard':['work/demo/qa/**'],
            'packages':[{'to':'delivery.zip','files':['video/final.mp4','copy.txt']}],
        }

    def put(self, name, data):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return p

    def plan(self):
        return archive.make_plan(self.root,self.spec)

    def destination(self):
        return self.root/'archive'/self.spec['date']/self.spec['project']

    def draft(self, *options):
        script = Path(archive.__file__).with_name('production.py')
        output = '.cache/archive/draft.json'
        subprocess.run([sys.executable, str(script), 'archive', '--root', str(self.root),
                        'init', 'demo', '--legacy', '--date', self.spec['date'], *options,
                        '--output', output], check=True, capture_output=True)
        draft = json.loads((self.root / output).read_text())
        draft['summary'] = self.spec['summary']
        return draft

    def staged_draft(self):
        self.put('work/stage/story.txt', b'script')
        draft = self.draft('--source', 'work/stage')
        draft['files'] = [{'source': 'work/stage/story.txt', 'to': 'story.txt', 'kind': 'script'}]
        return draft

    def test_staged_archive_keeps_original_trees_private_and_clears_all_three_entries(self):
        other = self.put('work/other/active.txt', b'unrelated')
        (self.root / 'work/demo/copy').symlink_to('../../outputs/demo/copy.txt')
        draft = self.staged_draft()
        self.assertCountEqual(draft['private_sources'], ['work/demo', 'outputs/demo'])
        plan = archive.make_plan(self.root, draft)
        archive.run_plan(self.root, plan)
        for name in ('work/stage', 'work/demo', 'outputs/demo'):
            self.assertFalse(os.path.lexists(self.root / name))
        vault = self.root / 'private/archives' / draft['date'] / 'demo'
        self.assertEqual((vault / 'work/demo/copy').read_bytes(), b'publication copy')
        self.assertEqual((vault / 'work/demo/qa/check.json').read_bytes(), b'process report')
        self.assertEqual((vault / 'outputs/demo/final.mp4').read_bytes(), b'finished video')
        self.assertEqual(set(archive.verify_folder(self.destination())), {'story.txt', 'README.md'})
        self.assertEqual(other.read_bytes(), b'unrelated')

    def test_change_to_original_during_staged_copy_stops_cleanup(self):
        plan = archive.make_plan(self.root, self.staged_draft())
        original = archive.copy_verified

        def resume_production(*args):
            original(*args)
            self.put('outputs/demo/copy.txt', b'edited after planning')

        with patch.object(archive, 'copy_verified', side_effect=resume_production):
            with self.assertRaises(ValueError):
                archive.run_plan(self.root, plan)
        self.assertEqual((self.root / 'outputs/demo/copy.txt').read_bytes(), b'edited after planning')
        self.assertTrue((self.root / 'work/demo/qa/check.json').is_file())
        self.assertTrue((self.root / 'work/stage/story.txt').is_file())

    def test_private_move_resumes_and_complete_receipt_rechecks_the_retained_files(self):
        plan = archive.make_plan(self.root, self.staged_draft())
        original = Path.rename

        def interrupt(path, dest):
            if path == self.root / 'outputs/demo':
                raise OSError('interrupted move')
            return original(path, dest)

        with patch.object(Path, 'rename', interrupt):
            with self.assertRaisesRegex(OSError, 'interrupted move'):
                archive.run_plan(self.root, plan)
        self.assertTrue((self.root / 'work/stage/story.txt').is_file())
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'complete')
        self.put('private/archives/2026-11-05/demo/outputs/demo/final.mp4', b'altered')
        fresh = self.put('work/demo/next.txt', b'new work')
        with self.assertRaisesRegex(ValueError, 'Private archive'):
            archive.run_plan(self.root, plan)
        self.assertEqual(fresh.read_bytes(), b'new work')

    def test_private_link_cannot_depend_on_a_source_due_for_deletion(self):
        (self.root / 'work/demo/copy').symlink_to('../../outputs/demo/copy.txt')
        draft = self.draft('--source', 'outputs/demo')
        draft['files'] = self.spec['files']
        with self.assertRaisesRegex(ValueError, 'leave the private archive'):
            archive.make_plan(self.root, draft)

    def test_corruption_before_checksum_creation_preserves_work_and_outputs(self):
        plan = self.plan()
        original = archive.build_package

        def corrupt(*args):
            original(*args)
            (self.destination() / 'video/final.mp4').write_bytes(b'wrong bytes')

        with patch.object(archive, 'build_package', side_effect=corrupt):
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                archive.run_plan(self.root, plan)
        self.assertTrue((self.root / 'work/demo/qa/check.json').is_file())
        self.assertEqual((self.root / 'outputs/demo/final.mp4').read_bytes(), b'finished video')

    def test_default_init_unlinks_only_existing_alias_and_retry_keeps_new_entry(self):
        alias = self.root / 'work/demo'
        target = self.root / 'private/original'
        alias.rename(target)
        alias.symlink_to(target, target_is_directory=True)
        draft = self.draft()
        self.assertEqual(draft['sources'], ['outputs/demo'])
        draft['files'] = self.spec['files']
        plan = archive.make_plan(self.root, draft)
        archive.run_plan(self.root, plan)
        self.assertFalse(os.path.lexists(alias))
        self.assertFalse(os.path.lexists(self.root / 'outputs/demo'))
        self.assertEqual((target / 'qa/check.json').read_bytes(), b'process report')
        alias.mkdir()
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'already_complete')
        self.assertTrue(alias.is_dir())

    def test_dangling_project_link_is_planned_and_removed(self):
        alias = self.root / 'work/demo'
        alias.rename(self.root / 'work/other')
        alias.symlink_to('../private/missing')
        draft = self.draft()
        self.assertEqual(draft['sources'], ['outputs/demo'])
        draft['files'] = self.spec['files']
        archive.run_plan(self.root, archive.make_plan(self.root, draft))
        self.assertFalse(os.path.lexists(alias))

    def test_staged_plan_rejects_new_directory_or_retargeted_link(self):
        work, outputs = self.root / 'work/demo', self.root / 'outputs/demo'
        work.rename(self.root / 'work/other')
        outputs.rename(self.root / 'outputs/other')
        work.symlink_to('other')
        plan = archive.make_plan(self.root, self.staged_draft())
        outputs.mkdir()
        with self.assertRaises(ValueError):
            archive.run_plan(self.root, plan)
        self.assertTrue(work.is_symlink())
        outputs.rmdir()
        work.unlink()
        work.symlink_to('../private/models')
        with self.assertRaises(ValueError):
            archive.run_plan(self.root, plan)
        self.assertEqual((work / 'existing.bin').read_bytes(), b'private model')
        self.assertTrue((self.root / 'work/stage/story.txt').is_file())

    def test_frozen_v4_plan_never_expands_cleanup_to_an_unselected_directory(self):
        self.spec.update(sources=['outputs/demo'], discard=[])
        plan = archive.make_plan(self.root, self.spec, plan_schema=4)
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'complete')
        self.assertTrue((self.root / 'work/demo/qa/check.json').is_file())
        self.assertFalse(os.path.lexists(self.root / 'outputs/demo'))

    def test_full_lifecycle_deduplicates_rebuilds_zip_and_protects_other_projects(self):
        self.put('outputs/demo/old.mp4',b'finished video')
        self.put('work/other/unrelated.txt',b'keep another project')
        self.spec['files'].append({'source':'outputs/demo/old.mp4','to':'history/old.mp4','kind':'video'})
        plan=self.plan()
        self.assertEqual(plan['aliases'],{'history/old.mp4':'video/final.mp4'})
        self.assertFalse(self.destination().exists())
        result=archive.run_plan(self.root,plan)
        self.assertEqual(result['status'],'complete')
        self.assertEqual((self.destination()/'video/final.mp4').read_bytes(),b'finished video')
        self.assertFalse((self.destination()/'history/old.mp4').exists())
        with zipfile.ZipFile(self.destination()/'delivery.zip') as z:
            self.assertEqual(set(z.namelist()),{'video/final.mp4','copy.txt','README.md'})
            self.assertNotIn('qa/check.json',z.namelist())
        self.assertEqual(len(archive.verify_folder(self.destination())),4)
        self.assertFalse((self.root/'work/demo').exists())
        self.assertFalse((self.root/'outputs/demo').exists())
        self.assertEqual((self.root/'private/models/existing.bin').read_bytes(),b'private model')
        self.assertTrue((self.root/'work/other/unrelated.txt').exists())
        self.put('work/demo/new-task.txt',b'a new task using the old directory name')
        self.assertEqual(archive.run_plan(self.root,plan)['status'],'already_complete')
        self.assertTrue((self.root/'work/demo/new-task.txt').exists())

    def test_copy_failure_leaves_sources_and_retry_resumes(self):
        plan=self.plan()
        original=archive.copy_verified
        def fail_copy(root,row,target):
            if row['to']=='copy.txt':raise OSError('disk full')
            return original(root,row,target)
        with patch.object(archive,'copy_verified',side_effect=fail_copy):
            with self.assertRaisesRegex(OSError,'disk full'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())
        self.assertTrue((self.root/'work/demo/qa/check.json').exists())
        self.put('.cache/archive/staging/interrupted-copy',b'partial cached bytes')
        self.assertEqual(archive.run_plan(self.root,plan)['status'],'complete')
        self.assertEqual(list((self.root/'.cache/archive/staging').iterdir()),[])

    def test_numbered_delivery_uses_original_html_and_nested_checksums(self):
        page = b'<main>offline</main>'
        self.put('outputs/demo/v7/index.html', page)
        self.put('outputs/demo/v8/index.html', b'unselected draft')
        draft = self.draft('--version', 'V7')
        draft['files'] = [
            {'source': 'outputs/demo/v7/index.html', 'kind': 'preview', 'to': 'index.html'},
            {**self.spec['files'][1], 'to': 'v7/copy.txt'},
        ]
        draft['html_replaces'] = [dict(source='outputs/demo/final.mp4', entry='index.html', verification='offline V7')]
        draft['discard'] = self.spec['discard'] + ['outputs/demo/v8/index.html']
        plan = archive.make_plan(self.root, draft)
        self.assertEqual(draft['files'][0]['to'], 'index.html')
        self.assertEqual(plan['spec']['html_replaces'][0]['entry'], 'v7/index.html')
        archive.run_plan(self.root, plan)
        folder = self.destination()
        self.assertEqual(set(archive.verify_folder(folder/'v7')), {'copy.txt', 'index.html'})
        self.assertEqual(set(archive.verify_folder(folder)),
                         {'README.md', 'v7/SHA256SUMS.txt', 'v7/copy.txt', 'v7/index.html'})
        self.assertEqual((folder/'v7/index.html').read_bytes(), page)
        self.assertIn('(v7/index.html)', (folder/'README.md').read_text())
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'already_complete')

    def test_versioned_bundle_and_private_resource_paths(self):
        self.put('work/demo/font.ttf', b'font')
        self.spec.update(version='v3', resources=[dict(source='work/demo/font.ttf', to='.cache/fonts/font.ttf')])
        plan = self.plan()
        self.assertEqual(plan['resources'][0]['to'], '.cache/fonts/font.ttf')
        archive.run_plan(self.root, plan)
        with zipfile.ZipFile(self.destination()/'v3/delivery.zip') as bundle:
            self.assertEqual(bundle.read('v3/copy.txt'), b'publication copy')

    def test_version_conflicts_rejected_before_writes(self):
        for invalid in ['../test','v0','v01','unknown',7]:
            with self.subTest(version=invalid), self.assertRaises(ValueError):
                archive.make_plan(self.root, dict(self.spec, version=invalid))
        self.spec['version'] = 'v7'
        for to in ('v6/video.mp4', 'v7/SHA256SUMS.txt'):
            self.spec['files'][0]['to'] = to
            with self.assertRaises(ValueError):
                self.plan()
        self.spec['files'][0].update(source='outputs/demo/v6/index.html', kind='preview', to='index.html')
        with self.assertRaisesRegex(ValueError, 'does not match'):
            self.plan()
        self.assertFalse(self.destination().exists())

    def test_preview_keeps_each_relative_path_independent_of_video_deduplication(self):
        self.put('outputs/demo/index.html', b'<script src="player.js"></script>')
        self.put('outputs/demo/player.js', b'const clips = ["media/a.mp4", "media/b.mp4"];')
        video = self.spec['files'][0]
        entries = [
            {'source': video['source'], 'to': 'v7/media/a.mp4', 'kind': 'preview'},
            {'source': video['source'], 'to': 'v7/media/b.mp4', 'kind': 'preview'},
            {'source': 'outputs/demo/player.js', 'to': 'v7/player.js', 'kind': 'preview'},
            {'source': 'outputs/demo/index.html', 'to': 'v7/index.html', 'kind': 'preview'},
        ]
        self.spec['files'].append({**video, 'to': 'old.mp4'})
        names = [row['to'] for row in entries]
        self.spec['packages'][0]['files'].extend(names)
        for first in (False, True):
            with self.subTest(preview_first=first):
                spec = deepcopy(self.spec)
                if first:
                    spec['files'][:0] = entries
                else:
                    spec['files'].extend(entries)
                plan = archive.make_plan(self.root, spec)
                self.assertEqual(plan['aliases'], {'old.mp4': 'video/final.mp4'})
                self.assertEqual({row['to'] for row in plan['files']}, set(names + ['video/final.mp4', 'copy.txt']))
        archive.run_plan(self.root, plan)
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'already_complete')
        verified = archive.verify_folder(self.destination())
        with zipfile.ZipFile(self.destination() / 'delivery.zip') as bundle:
            for name in names:
                self.assertIn(name, verified)
                self.assertEqual(bundle.read(name), (self.destination() / name).read_bytes())

    def test_verified_html_omits_only_the_standalone_export(self):
        self.put('outputs/demo/index.html', b'<video src="clip.mp4"></video>')
        self.put('outputs/demo/clip.mp4', b'one shot')
        source = 'outputs/demo/final.mp4'
        movie_hash = archive.file_info(self.root / source)['sha256']
        self.spec['packages'] = []
        self.spec['files'] = self.spec['files'][1:] + [
            {'source': 'outputs/demo/' + name, 'kind': 'preview', 'to': 'v1/' + name}
            for name in ['index.html', 'clip.mp4']]
        choice = {'source': source, 'entry': 'v1/index.html', 'verification': '开头、跳播、片尾及音画字幕通过。'}
        self.spec['html_replaces'] = [choice]
        for override in [{'source': 'outputs/demo/clip.mp4'}, {'entry': 'v2/index.html'}, {'verification': ' '}]:
            spec = deepcopy(self.spec)
            spec['html_replaces'] = [{**choice, **override}]
            with self.subTest(override=override), self.assertRaises(ValueError):
                archive.make_plan(self.root, spec)
        self.spec['approval'] = {'source': source, 'sha256': movie_hash, 'quote': '确认此版'}
        with self.assertRaisesRegex(ValueError, 'approved video'):
            self.plan()
        del self.spec['approval']
        page = self.root / 'outputs/demo/index.html'
        for tag in ('<video src="final.mp4#t=3"></video>', f'<a href="{(self.root / source).as_uri()}">下载</a>'):
            page.write_text(tag)
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, 'unselected MP4'):
                self.plan()
        page.write_text('<video src="clip.mp4"></video>')
        plan = self.plan()
        self.assertEqual(plan['omitted_mp4'], {source: movie_hash})
        archive.run_plan(self.root, plan)
        self.assertEqual(set(archive.verify_folder(self.destination())),
                         {'README.md', 'copy.txt', 'v1/index.html', 'v1/clip.mp4'})
        self.assertIn(movie_hash, (self.destination() / 'README.md').read_text())

    def test_omission_respects_first_html_base_href_and_rejects_unsafe_bases(self):
        page = self.put('outputs/demo/index.html', b'')
        self.put('outputs/demo/assets/clip.mp4', b'one shot')
        self.spec['packages'] = []
        self.spec['files'] = self.spec['files'][1:] + [
            dict(source='outputs/demo/' + name, kind='preview', to='preview/' + name)
            for name in ('index.html', 'assets/clip.mp4')]
        self.spec['html_replaces'] = [dict(source='outputs/demo/final.mp4', entry='preview/index.html',
                                           verification='Synthetic offline check')]
        video = '<video src="clip.mp4?quality=high#t=1"></video>'
        for base in ('assets/', './assets/?v=1', 'assets/page.html', 'assets/.'):
            with self.subTest(base=base):
                page.write_text(f'<base target="_blank"><base href="{base}"><base href="ignore/">' + video)
                self.assertIn('outputs/demo/final.mp4', self.plan()['omitted_mp4'])
        self.spec['files'][-1]['to'] = 'preview/clip.mp4'
        page.write_text('<base href="assets/">' + video)
        with self.assertRaisesRegex(ValueError, 'unselected MP4'):
            self.plan()
        for base in ('https://example.org/', '//host/', '/assets/', 'file:///tmp/', '../', '%2e%2e/'):
            with self.subTest(base=base), self.assertRaisesRegex(ValueError, 'base href'):
                page.write_text(f'<base href="{base}">' + video)
                self.plan()
        page.write_text('<base href=""><base href="assets/">' + video)
        self.assertIn('outputs/demo/final.mp4', self.plan()['omitted_mp4'])

    def test_preview_needs_its_own_entry_point_in_destination_tree(self):
        self.put('outputs/demo/index.html', b'<video src="media/clip.mp4"></video>')
        self.spec['files'].append({'source': 'outputs/demo/final.mp4', 'to': 'v7/media/clip.mp4', 'kind': 'preview'})
        for entry, kind in (('v6/index.html', 'preview'), ('v7/index.html', 'document'), ('v7/page.html', 'preview')):
            with self.subTest(entry=entry, kind=kind):
                spec = deepcopy(self.spec)
                spec['files'].append({'source': 'outputs/demo/index.html', 'to': entry, 'kind': kind})
                with self.assertRaisesRegex(ValueError, 'preview index.html'):
                    archive.make_plan(self.root, spec)

    def test_preview_checks_zip_member_extension_and_rejects_raw_zip(self):
        source = 'outputs/demo/preview.zip'
        with zipfile.ZipFile(self.root / source, 'w') as bundle:
            bundle.writestr('site/index.html', b'<script src="player.js"></script>')
            bundle.writestr('site/player.js', b'const duration = 12;')
        self.spec['files'].append({'source': source, 'member': 'site/index.html', 'to': 'v2/index.html', 'kind': 'preview'})
        player = {'source': source, 'member': 'site/player.js', 'to': 'v2/player.js', 'kind': 'preview'}
        self.spec['files'].append(player)
        self.plan()
        player['to'] = 'v2/player.css'
        with self.assertRaisesRegex(ValueError, 'preview file extension'):
            self.plan()
        del player['member']
        with self.assertRaisesRegex(ValueError, 'specific ZIP member'):
            self.plan()

    def test_preview_media_cannot_stand_in_for_an_approved_video(self):
        video = self.spec['files'][0]
        video['kind'] = 'preview'
        self.put('outputs/demo/index.html', b'<video src="final.mp4"></video>')
        self.spec['files'].append({'source': 'outputs/demo/index.html', 'to': 'video/index.html', 'kind': 'preview'})
        self.spec['approval'] = {'source': video['source'], 'quote': '可以发',
                                 'sha256': archive.file_info(self.root / video['source'])['sha256']}
        with self.assertRaisesRegex(ValueError, 'Select the approved video'):
            self.plan()

    def test_partial_cleanup_can_resume_after_verifying_archive(self):
        plan=self.plan();original=Path.unlink;failed=[False]
        def fail_once(path,*args,**kwargs):
            if path==self.root/'outputs/demo/final.mp4' and not failed[0]:
                failed[0]=True;raise OSError('interrupted cleanup')
            return original(path,*args,**kwargs)
        with patch.object(Path,'unlink',fail_once):
            with self.assertRaisesRegex(OSError,'interrupted cleanup'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())
        self.assertEqual(archive.run_plan(self.root,plan)['status'],'complete')

    def test_failed_completion_receipt_cannot_delete_a_recreated_staging_file(self):
        draft = self.staged_draft()
        name = 'work/stage/intermediate.txt'
        self.put(name, b'generated')
        draft['discard'] = [name]
        plan = archive.make_plan(self.root, draft)
        save = archive.save_json

        def fail_last(path, receipt, **kwargs):
            if receipt['phase'] == 'complete':
                raise OSError('receipt write failed')
            save(path, receipt, **kwargs)

        with patch.object(archive, 'save_json', side_effect=fail_last):
            with self.assertRaisesRegex(OSError, 'receipt write failed'):
                archive.run_plan(self.root, plan)
        self.assertFalse((self.root/'work/stage').exists())
        recreated = self.put(name, b'generated')
        with self.assertRaisesRegex(ValueError, 'replaced'):
            archive.run_plan(self.root, plan)
        self.assertEqual(recreated.read_bytes(), b'generated')
        self.assertEqual((self.destination()/'story.txt').read_bytes(), b'script')
        recreated.unlink()
        recreated.parent.rmdir()
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'complete')

    def test_partial_cleanup_rejects_identical_recreated_file_in_original_directory(self):
        plan = self.plan()
        name = 'work/demo/qa/check.json'
        with patch.object(Path, 'rmdir', side_effect=OSError('interrupted')):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                archive.run_plan(self.root, plan)
        self.assertFalse((self.root/name).exists())
        recreated = self.put(name, b'process report')
        with self.assertRaisesRegex(ValueError, 'replaced'):
            archive.run_plan(self.root, plan)
        self.assertEqual(recreated.read_bytes(), b'process report')

    def test_legacy_verified_receipt_stops_before_deleting_a_new_file(self):
        plan = archive.make_plan(self.root, self.spec, plan_schema=4)
        with patch.object(Path, 'rmdir', side_effect=OSError('interrupted')):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                archive.run_plan(self.root, plan)
        path = self.root/'.cache/archive'/f"{plan['plan_id']}.receipt.json"
        receipt = json.loads(path.read_text())
        del receipt['source_ids']
        archive.save_json(path, receipt)
        recreated = self.put('work/demo/qa/check.json', b'process report')
        with self.assertRaisesRegex(ValueError, 'replaced'):
            archive.run_plan(self.root, plan)
        self.assertEqual(recreated.read_bytes(), b'process report')

    def test_new_or_changed_files_after_plan_block_any_archive_mutation(self):
        plan=self.plan();self.put('work/demo/new.wav',b'ongoing narration')
        with self.assertRaisesRegex(ValueError,'Sources changed'):archive.run_plan(self.root,plan)
        self.assertFalse(self.destination().exists())
        (self.root/'work/demo/new.wav').unlink()
        self.put('outputs/demo/final.mp4',b'changed video!')
        with self.assertRaisesRegex(ValueError,'Sources changed'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'outputs/demo/copy.txt').exists())

    def test_change_during_copy_preserves_all_sources(self):
        plan=self.plan();original=archive.copy_verified
        def change_source(root,row,target):
            original(root,row,target)
            if row['to']=='copy.txt':self.put('work/demo/qa/new.json',b'new process result')
        with patch.object(archive,'copy_verified',side_effect=change_source):
            with self.assertRaisesRegex(ValueError,'Sources changed'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())

    def test_new_file_during_cleanup_is_never_recursively_deleted(self):
        plan=self.plan();original=Path.unlink
        def add_file(path,*args,**kwargs):
            result=original(path,*args,**kwargs)
            if path==self.root/'work/demo/qa/check.json':
                self.put('work/demo/qa/new-task.txt',b'new task data')
            return result
        with patch.object(Path,'unlink',add_file):
            with self.assertRaises(OSError):archive.run_plan(self.root,plan)
        self.assertEqual((self.root/'work/demo/qa/new-task.txt').read_bytes(),b'new task data')
        self.assertEqual((self.destination()/'video/final.mp4').read_bytes(),b'finished video')
        with self.assertRaisesRegex(ValueError,'new files appeared'):archive.run_plan(self.root,plan)

    def test_resource_tamper_after_copy_blocks_source_cleanup(self):
        self.put('work/demo/reference.wav',b'authorized reference')
        self.spec['resources']=[{'source':'work/demo/reference.wav','to':'private/voice/demo/reference.wav'}]
        plan=self.plan();original=archive.build_package
        def change_resource(*args):
            original(*args)
            self.put('private/voice/demo/reference.wav',b'changed resource')
        with patch.object(archive,'build_package',side_effect=change_resource):
            with self.assertRaisesRegex(ValueError,'Preserved resource changed'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'work/demo/reference.wav').exists())
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())

    def test_archive_tamper_blocks_cleanup_retry(self):
        plan=self.plan()
        with patch.object(Path,'rmdir',side_effect=OSError('pause cleanup')):
            with self.assertRaises(OSError):archive.run_plan(self.root,plan)
        (self.destination()/'video/final.mp4').write_bytes(b'tampered archive')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):archive.run_plan(self.root,plan)

    def test_unknown_files_require_explicit_classification(self):
        self.put('outputs/demo/extra.wav',b'do not silently lose this')
        with self.assertRaisesRegex(ValueError,'Unclassified'):self.plan()

    def test_reusable_font_requires_preservation_even_under_broad_discard(self):
        self.put('work/demo/font.otf',b'reusable font')
        self.spec['discard']=['work/demo/**']
        with self.assertRaisesRegex(ValueError,'reusable resource'):self.plan()
        self.spec['resources']=[{'source':'work/demo/font.otf','to':'.cache/fonts/demo.otf'}]
        archive.run_plan(self.root,self.plan())
        self.assertEqual((self.root/'.cache/fonts/demo.otf').read_bytes(),b'reusable font')

    def test_reusable_resource_collision_does_not_overwrite(self):
        self.put('work/demo/reference.wav',b'new reference')
        target=self.put('private/voice/demo/reference.wav',b'existing reference')
        self.spec['resources']=[{'source':'work/demo/reference.wav','to':'private/voice/demo/reference.wav'}]
        with self.assertRaisesRegex(ValueError,'resource target differs'):self.plan()
        self.assertEqual(target.read_bytes(),b'existing reference')

    def test_identical_resource_copies_share_one_preserved_target(self):
        for name in ['font.otf', 'bundle/font.otf']:
            self.put('work/demo/'+name,b'same font')
            self.spec['resources'].append({'source':'work/demo/'+name,'to':'.cache/fonts/shared.otf'})
        plan=self.plan()
        self.assertEqual(len(plan['resources']),1)
        archive.run_plan(self.root,plan)
        self.assertEqual((self.root/'.cache/fonts/shared.otf').read_bytes(),b'same font')
        self.assertFalse((self.root/'work/demo').exists())

    def test_different_resources_cannot_share_new_target(self):
        for name in ['font.otf', 'other.otf']:
            self.put('work/demo/'+name,name.encode())
            self.spec['resources'].append({'source':'work/demo/'+name,'to':'.cache/fonts/shared.otf'})
        with self.assertRaisesRegex(ValueError,'contents differ'):self.plan()
        self.assertFalse((self.root/'.cache/fonts/shared.otf').exists())

    def test_existing_archive_is_never_merged_or_overwritten(self):
        plan=self.plan();self.destination().mkdir(parents=True)
        note=self.destination()/'old.txt';note.write_text('existing archive')
        with self.assertRaisesRegex(ValueError,'Destination already exists'):archive.run_plan(self.root,plan)
        self.assertEqual(note.read_text(),'existing archive')
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())

    def test_selected_zip_member_survives_without_process_files(self):
        path=self.root/'outputs/demo/old.zip'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('episode/final.wav',b'final audio')
            z.writestr('episode/check.json',b'old process log')
        self.spec['files'].append({'source':'outputs/demo/old.zip','member':'episode/final.wav',
                                   'to':'audio.wav','kind':'audio'})
        self.spec['packages'][0]['files'].append('audio.wav')
        archive.run_plan(self.root,self.plan())
        self.assertEqual((self.destination()/'audio.wav').read_bytes(),b'final audio')
        with zipfile.ZipFile(self.destination()/'delivery.zip') as z:
            self.assertNotIn('episode/check.json',z.namelist())

    def test_prompt_json_is_preserved_without_process_log(self):
        content=b'{"prompt":"Create a landscape poster"}'
        self.put('work/demo/prompts.json',content)
        self.spec['files'].append({'source':'work/demo/prompts.json','to':'prompts/poster.json','kind':'prompt'})
        archive.run_plan(self.root,self.plan())
        self.assertEqual((self.destination()/'prompts/poster.json').read_bytes(),content)
        self.assertFalse((self.destination()/'qa/check.json').exists())
        self.assertFalse((self.root/'work/demo').exists())

    def test_prompt_cannot_be_lost_under_broad_discard(self):
        self.put('work/demo/海报提示词.json',b'{"prompt":"poster"}')
        self.spec['discard']=['work/demo/**']
        with self.assertRaisesRegex(ValueError,'prompt: preserve explicitly'):self.plan()

    def test_zip_traversal_and_zip_symlink_are_rejected(self):
        path=self.root/'outputs/demo/old.zip'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('../outside.wav',b'bad path')
            entry=zipfile.ZipInfo('reference.wav');entry.create_system=3
            entry.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(entry,'/outside')
        for member in ['../outside.wav','reference.wav']:
            self.spec['files']=self.spec['files'][:2]+[{'source':'outputs/demo/old.zip','member':member,'to':'audio.wav','kind':'audio'}]
            with self.subTest(member=member),self.assertRaises(ValueError):self.plan()

    def test_private_root_cleanup_symlink_and_traversal_are_rejected(self):
        for source in ['private/voice','work','outputs','work/demo/../other','archive/2026-11-05']:
            spec=deepcopy(self.spec);spec['sources']=[source]
            with self.subTest(source=source),self.assertRaises(ValueError):archive.make_plan(self.root,spec)
        self.put('outside.mp4',b'outside')
        (self.root/'outputs/demo/final.mp4').unlink()
        (self.root/'outputs/demo/final.mp4').symlink_to(self.root/'outside.mp4')
        with self.assertRaisesRegex(ValueError,'Symlink'):self.plan()

    def test_edited_plan_is_rejected_before_deleting_sources(self):
        plan=self.plan();plan['files']=[]
        with self.assertRaisesRegex(ValueError,'Plan changed'):archive.run_plan(self.root,plan)
        self.assertTrue((self.root/'outputs/demo/final.mp4').exists())

    def test_schema_is_discoverable_from_the_public_entrypoint(self):
        script = Path(archive.__file__).with_name('production.py')
        result = subprocess.run([sys.executable, str(script), 'archive', 'schema'],
                                check=True, text=True, capture_output=True)
        schema = json.loads(result.stdout)
        self.assertEqual(set(schema['required']) - self.spec.keys(), set())
        fields = schema['properties']
        self.assertEqual(fields['discard']['items']['type'], 'string')
        selection = fields['files']['items']
        self.assertEqual(set(selection['properties']['kind']['enum']), set(archive.KINDS))
        self.assertEqual(set(selection['required']), {'source', 'kind', 'to'})

    def test_index_lists_each_film_hash_even_without_a_structured_approval(self):
        self.put('outputs/demo/cut.mp4', b'other cut')
        self.spec['files'].append({'source':'outputs/demo/cut.mp4','kind':'video','to':'video/cut.mp4'})
        plan = self.plan()
        archive.run_plan(self.root, plan)
        index = (self.destination() / 'README.md').read_text()
        for row in plan['files']:
            if row['kind'] == 'video':
                self.assertIn(f"- `{row['to']}` · SHA-256 `{row['sha256']}`", index)
        self.assertNotIn('用户原话', index)

    def test_legacy_frozen_plan_keeps_its_original_index_and_can_retry(self):
        plan = archive.make_plan(self.root, self.spec, plan_schema=1)
        archive.run_plan(self.root, plan)
        index = (self.destination() / 'README.md').read_text()
        self.assertIn('- `video/final.mp4`\n', index)
        self.assertNotIn('SHA-256', index)
        self.assertEqual(archive.run_plan(self.root, plan)['status'], 'already_complete')

    def test_only_older_interrupted_plans_accept_a_zip_with_the_local_index(self):
        for version in (archive.PLAN_SCHEMA, 2):
            with self.subTest(version=version):
                self.spec['project'] = f'demo-{version}'
                plan = archive.make_plan(self.root, self.spec, plan_schema=version)
                with patch.object(archive, 'build_package', side_effect=OSError('interrupted')):
                    with self.assertRaises(OSError):
                        archive.run_plan(self.root, plan)
                package = self.spec['packages'][0]
                with zipfile.ZipFile(self.destination() / package['to'], 'w') as bundle:
                    for name in package['files'] + ['README.md']:
                        bundle.write(self.destination() / name, name)
                if version == 2:
                    self.assertEqual(archive.run_plan(self.root, plan)['status'], 'complete')
                else:
                    with self.assertRaisesRegex(ValueError, 'ZIP verification failed: README'):
                        archive.run_plan(self.root, plan)
                    self.assertTrue((self.root / 'outputs/demo/final.mp4').exists())

    def test_discard_objects_identify_the_wrong_field(self):
        self.spec['discard'] = [{'path': 'work/demo/qa/check.json', 'reason': 'inspection only'}]
        with self.assertRaisesRegex(ValueError, r'discard\[0\].*glob string'):
            self.plan()

    def test_multiline_approval_preserves_whitespace_and_legacy_index_on_retry(self):
        source = 'outputs/demo/final.mp4'
        quote = '允许  发这一版。\n```\n# 先别发旧版'
        self.spec['approval'] = {'source': source, 'quote': quote,
                                 'sha256': archive.file_info(self.root / source)['sha256']}
        for version in (archive.PLAN_SCHEMA, 3, 2):
            with self.subTest(version=version):
                self.spec['project'] = f'quote-{version}'
                plan = archive.make_plan(self.root, self.spec, plan_schema=version)
                with patch.object(archive, 'build_package', side_effect=OSError('interrupted')):
                    with self.assertRaises(OSError):
                        archive.run_plan(self.root, plan)
                index = (self.destination() / 'README.md').read_text()
                expected = quote if version < 4 else f'\n\n````\n{quote}\n````\n'
                self.assertIn(f'用户原话：{expected}\n对应成片：', index)
                # Re-enter the copying phase with an already-written index.
                with patch.object(archive, 'build_package', side_effect=OSError('retried')):
                    with self.assertRaisesRegex(OSError, 'retried'):
                        archive.run_plan(self.root, plan)

    def test_init_binds_user_quote_to_exact_video_and_archive_index(self):
        script = Path(archive.__file__).with_name('production.py')
        draft_path = '.cache/archive/draft.json'
        command = [sys.executable, str(script), 'archive', '--root', str(self.root), 'init', 'demo',
                   '--output', draft_path, '--unknown-date', '--approved-video', 'outputs/demo/final.mp4', '--approval-quote', '这版可以发']
        subprocess.run(command, check=True, capture_output=True)
        draft = json.loads((self.root / draft_path).read_text())
        self.assertEqual(draft['date'], '日期待核对')
        approval = draft['approval']
        self.spec['approval'] = approval
        original = (self.root / approval['source']).read_bytes()
        self.put(approval['source'], b'another version')
        with self.assertRaisesRegex(ValueError, 'Approved video hash'):
            self.plan()
        self.put(approval['source'], original)
        self.spec['packages'][0]['files'] = ['copy.txt']
        archive.run_plan(self.root, self.plan())
        index = (self.destination() / 'README.md').read_text()
        for expected in ('这版可以发', 'video/final.mp4', approval['sha256']):
            self.assertIn(expected, index)
        with zipfile.ZipFile(self.destination() / 'delivery.zip') as bundle:
            self.assertEqual(set(bundle.namelist()), {'copy.txt', 'README.md'})
            readme = bundle.read('README.md').decode('utf-8')
            self.assertIn('copy.txt', readme)
            for private in (approval['quote'], self.spec['summary'], 'video/final.mp4', approval['sha256']):
                self.assertNotIn(private, readme)

    def test_unknown_historical_date_is_supported(self):
        self.spec['date']='日期待核对'
        result=archive.run_plan(self.root,self.plan())
        self.assertIn('archive/日期待核对/demo',result['archive'])

    def test_cli_plan_and_production_entry_are_executable(self):
        script=Path(archive.__file__)
        subprocess.run([sys.executable,str(script),'--root',str(self.root),'init','demo',
                        '--output','.cache/archive/draft.json'],check=True,capture_output=True)
        draft=json.loads((self.root/'.cache/archive/draft.json').read_text())
        self.assertIn('work/demo/qa/check.json',draft['_inventory'])
        (self.root/'.cache/archive/draft.json').write_text(json.dumps(self.spec))
        production=script.with_name('production.py')
        result=subprocess.run([sys.executable,str(production),'archive','--root',str(self.root),'plan',
                               '.cache/archive/draft.json','--output','.cache/archive/plan.json'],check=True,capture_output=True,text=True)
        self.assertEqual(json.loads(result.stdout)['archive'],'archive/2026-11-05/demo')
        subprocess.run([sys.executable,str(script),'--root',str(self.root),'run','.cache/archive/plan.json'],check=True,capture_output=True)
        verified=subprocess.run([sys.executable,str(script),'--root',str(self.root),'verify','archive/2026-11-05/demo'],check=True,capture_output=True,text=True)
        self.assertTrue(json.loads(verified.stdout)['valid'])


if __name__ == '__main__':
    unittest.main()
