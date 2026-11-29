# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import archive_project
import prompt_store


class PromptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / 'work/demo'
        self.project.mkdir(parents=True)

    def record(self, text):
        return prompt_store.save_prompt(self.project, text, tool='ImageGen', purpose='封面')

    def draft(self, *flags):
        draft = '.cache/archive/draft.json'
        subprocess.run([sys.executable, str(SCRIPTS / 'production.py'), 'archive', '--root',
                        str(self.root), 'init', 'demo', '--output', draft, *flags], check=True,
                       capture_output=True)
        spec = json.loads((self.root / draft).read_bytes())
        (self.project / 'video.mp4').write_bytes(b'archive fixture')
        spec['files'].append({'source': 'work/demo/video.mp4', 'to': 'video.mp4', 'kind': 'video'})
        spec.update(summary='测试', discard=['work/demo/**'])
        return spec

    def test_concurrent_revisions_preserve_every_use_and_exact_bytes(self):
        texts = ['构图\r\n含引号 "。\n', '重绘构图\n'] * 8
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            records = list(pool.map(self.record, texts))
        for text, result in zip(texts, records):
            self.assertEqual(result['prompt'], text)
            self.assertEqual(Path(result['path']).read_bytes(), text.encode())
        folder = self.project / '提示词'
        self.assertEqual(len(prompt_store.check_store(folder)), 2)
        self.assertEqual(len(prompt_store.load_index(folder)['calls']), len(texts))

    def test_cli_to_archive_checks_inputs_and_stops_cleanup_after_changes(self):
        raw = b'line one\r\nline two\n'
        cmd = [sys.executable, str(SCRIPTS / 'production.py'), 'record-prompt', str(self.project),
               '--tool', 'illustration', '--purpose', 'frame']
        result = json.loads(subprocess.run(cmd, input=raw, check=True, capture_output=True).stdout)
        body = Path(result['path'])
        spec = self.draft()
        row = next(row for row in spec['files'] if row['source'].endswith(body.name))
        spec['files'].remove(row)
        with self.assertRaisesRegex(ValueError, '漏选提示词'):
            archive_project.make_plan(self.root, spec)
        spec['files'].append(row)
        for data in (b'', b'null', b'changed'):
            body.write_bytes(data)
            with self.assertRaises(ValueError):
                archive_project.make_plan(self.root, spec)
        body.unlink()
        with self.assertRaisesRegex(ValueError, '缺少提示词原文'):
            archive_project.make_plan(self.root, spec)
        body.write_bytes(raw)
        plan = archive_project.make_plan(self.root, spec)
        self.record('another revision')
        with self.assertRaisesRegex(ValueError, 'Sources changed'):
            archive_project.run_plan(self.root, plan)
        self.assertTrue(body.exists())

    def test_missing_all_records_and_unlogged_generation(self):
        spec = self.draft()
        with self.assertRaisesRegex(ValueError, '没有提示词调用记录'):
            archive_project.make_plan(self.root, spec)
        spec['no_prompt_reason'] = '仅整理已有原声剪辑'
        archive_project.make_plan(self.root, spec)
        missing = hashlib.sha256(b'unrecorded').hexdigest()
        (self.project / 'delivery-v3.json').write_text(json.dumps({'schema_version': 1,
            'artifacts': {'poster': {'generation': {'method': 'imagegen', 'prompt': {'sha256': missing}}}}}))
        with self.assertRaisesRegex(ValueError, '未登记'):
            archive_project.make_plan(self.root, spec)
        del spec['no_prompt_reason']
        self.record('other')
        spec['files'].extend(archive_project.prompt_records(
            self.root, archive_project.inventory(self.root, spec['sources']))[0])
        with self.assertRaisesRegex(ValueError, '未登记'):
            archive_project.make_plan(self.root, spec)

    def test_archive_keeps_identical_narration_text_in_prompt_folder(self):
        result = self.record('actual text')
        spec = self.draft()
        (self.project / 'script.txt').write_text(result['prompt'])
        spec['files'].insert(0, {'source': 'work/demo/script.txt', 'to': '口播稿.txt', 'kind': 'script'})
        plan = archive_project.make_plan(self.root, spec)
        archive_project.run_plan(self.root, plan)
        dest = self.root / 'archive' / spec['date'] / 'demo'
        folder = next(dest.rglob(prompt_store.INDEX)).parent
        self.assertEqual(prompt_store.check_store(folder), {result['sha256']})
        self.assertFalse(self.project.exists())

    def test_init_records_brief_and_external_revisions_use_the_same_store(self):
        project = self.root / 'work/new'
        brief = self.root / 'brief.txt'
        brief.write_bytes('初始要求\r\n'.encode())
        subprocess.run([sys.executable, str(SCRIPTS / 'production.py'), 'init', str(project),
                        '--title', '标题', '--subtitle', '说明', '--prompt-file', str(brief)],
                       capture_output=True, check=True)
        prompt_store.save_prompt(project, '实际修订要求', tool='制作任务', purpose='第二版')
        calls = prompt_store.load_index(project / '提示词')['calls']
        self.assertEqual(len(calls), 2)
        self.assertEqual((project / '提示词' / (calls[0]['sha256'] + '.txt')).read_bytes(), brief.read_bytes())

    def test_recording_rejects_blank_and_linked_store(self):
        for value in ('', '  \r\n', 'undefined', 'null'):
            with self.assertRaises(ValueError):
                self.record(value)
        (self.project / '提示词').symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, '符号链接'):
            self.record('real text')
