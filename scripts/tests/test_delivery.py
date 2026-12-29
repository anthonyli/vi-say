from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_delivery import check, main, SELF_MEDIA
from revise_delivery import create
from audio_timing import ffmpeg

class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            movie = Path(tmp) / 'film.mp4'
            subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=32x32:r=1:d=1',
                            '-c:v', 'libx264', str(movie)], check=True)
            cls.movie_bytes = movie.read_bytes()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name);self.manifest = self.root/'delivery.json'
        self.doc = {'schema_version':1,'profile':'self_media_narrated','artifacts':{}}
        sizes = {'poster_16x9':(160,90),'poster_4x3':(120,90),'poster_3x4':(90,120)}
        for role in SELF_MEDIA:
            p=self.root/(role+('.png' if role in sizes else '.mp4' if role == 'video' else '.txt'))
            if role in sizes:Image.new('RGB',sizes[role]).save(p)
            elif role == 'video':p.write_bytes(self.movie_bytes)
            else:p.write_text('synthetic test fixture')
            self.bind(role,p)
    def bind(self,role,p):
        self.doc['artifacts'][role]={'path':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
        if role.startswith('poster_'):
            prompt=self.root/'prompt.txt';prompt.write_text('Actual generation prompt fixture')
            ref=self.root/'reference.png'
            Image.new('RGB',(10,10)).save(ref)
            def binding(f):return {'path':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
            self.doc['artifacts'][role]['generation']={'method':'imagegen','prompt':binding(prompt),'references':[binding(ref)]}
    def run_check(self):
        self.manifest.write_text(json.dumps(self.doc));return check(self.manifest)

    def test_publishing_guide_example_passes_real_delivery_template(self):
        root = Path(__file__).resolve().parents[2]
        guide = (root / 'references/common/publishing-copy.md').read_text(encoding='utf-8')
        sample = guide.split('```text\n', 1)[1].split('\n```', 1)[0]
        path = self.root / '发布文案.txt'
        path.write_text(sample, encoding='utf-8')
        self.bind('publishing_copy', path)
        template = json.loads((root / 'assets/acceptance/delivery.template.json').read_text())
        self.doc['artifacts']['publishing_copy']['format'] = template['artifacts']['publishing_copy']['format']
        self.assertTrue(self.run_check()['complete'])

    def test_new_titled_copy_validates_structure_without_changing_legacy_handoffs(self):
        path = self.root / '发布文案.txt'
        for content, valid in [('河上有桥，为什么还留着渡口？', False), ('标题：渡口\n正文', False),
                               ('标题：   \n\n正文', False), ('标题：渡口\n\n桥下还有渡船。', True)]:
            with self.subTest(content=content):
                path.write_text(content, encoding='utf-8')
                self.bind('publishing_copy', path)
                self.assertTrue(self.run_check()['complete'])
                self.doc['artifacts']['publishing_copy']['format'] = 'titled-zh-text'
                self.assertEqual(self.run_check()['complete'], valid)

    def test_preview_promotion_checks_new_copy_but_reuses_existing_legacy_copy(self):
        template = Path(__file__).resolve().parents[2] / 'assets/acceptance/delivery.template.json'
        expected = json.loads(template.read_text())['artifacts']['publishing_copy']
        path = self.root / '发布文案.txt'
        path.write_text('旧稿没有标题')
        self.bind('publishing_copy', path)
        legacy = self.doc['artifacts']['publishing_copy']
        for case, binding in [('new', None), ('pending', {'path': '', 'sha256': ''}),
                              ('replace', legacy), ('reuse', legacy)]:
            with self.subTest(case=case):
                artifacts = {'preview': self.doc['artifacts']['script']}
                if binding is not None:
                    artifacts['publishing_copy'] = binding
                self.manifest.write_text(json.dumps({'schema_version': 1, 'profile': 'html_preview',
                                                     'artifacts': artifacts}))
                release = self.root / f'{case}.json'
                create(self.manifest, release, ['publishing_copy'] if case == 'replace' else [],
                       '确认前审，生成正式交付', promote=True)
                doc = json.loads(release.read_text())
                copy = doc['artifacts']['publishing_copy']
                if case != 'reuse':
                    self.assertEqual(copy, expected)
                    copy.update(legacy)
                doc['artifacts'].update({role: item for role, item in self.doc['artifacts'].items()
                                         if role != 'publishing_copy'})
                release.write_text(json.dumps(doc))
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(main([str(release), '--handoff']), 0 if case == 'reuse' else 1)

    def test_complete_is_not_quality_approval(self):
        r=self.run_check();self.assertTrue(r['complete']);self.assertFalse(r['quality_assessed'])

    def test_webm_preview_cannot_be_reinserted_as_final_video(self):
        proxy = self.root / 'review.webm'
        proxy.write_bytes(b'\x1aE\xdf\xa3webm')
        proxy_item = {'path': proxy.name, 'sha256': hashlib.sha256(proxy.read_bytes()).hexdigest()}
        review = self.root / 'review.json'
        review.write_text(json.dumps(dict(schema_version=1, profile='custom', required=['video'],
            scope_reason='前审', scope_basis=dict(kind='standalone_artifact', request='只要预览'),
            artifacts={'video': proxy_item})))
        self.assertTrue(check(review)['complete'])
        create(review, self.manifest, [], '生成正式版', promote=True)
        release = json.loads(self.manifest.read_text())
        self.assertFalse(release['artifacts']['video']['path'])
        release['artifacts'].update(self.doc['artifacts'])
        self.doc = release
        self.assertTrue(self.run_check()['complete'])
        for name in ('review.webm', 'renamed.mp4'):
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(proxy.read_bytes())
                self.bind('video', path)
                result = self.run_check()
                self.assertFalse(result['complete'])
                self.assertIn('MP4', ' '.join(result['errors']))
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(main([str(self.manifest), '--handoff']), 1)

    def test_mp4_container_without_a_video_stream_is_not_a_film(self):
        audio = self.root / 'audio-only.mp4'
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'sine=d=0.25',
                        '-c:a', 'aac', str(audio)], check=True)
        self.bind('video', audio)
        self.assertIn('MP4', ' '.join(self.run_check()['errors']))

    def test_handoff_lists_publishable_files_only_after_complete_check(self):
        copy_file = self.root / '发布文案.txt'
        copy_file.write_text('标题：录屏实测\n\n可直接复制的正文。')
        self.bind('publishing_copy', copy_file)
        self.run_check()
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.manifest), '--handoff']), 0)
        from urllib.parse import unquote
        for role in SELF_MEDIA:
            self.assertIn(self.doc['artifacts'][role]['path'], unquote(output.getvalue()))
        self.assertIn(copy_file.read_text(), output.getvalue())
        copy_file.write_text(' \n')
        self.bind('publishing_copy', copy_file)
        self.run_check()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(self.manifest), '--handoff']), 1)
        del self.doc['artifacts']['publishing_copy']
        self.run_check()
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.manifest), '--handoff']), 1)
        self.assertIn('publishing_copy: missing artifact', output.getvalue())
        self.assertNotIn('[成片]', output.getvalue())
        self.doc.update(profile='html_preview', artifacts={'preview':self.doc['artifacts']['video']})
        self.assertTrue(self.run_check()['complete'])
        with redirect_stdout(io.StringIO()):
            self.assertNotEqual(main([str(self.manifest), '--handoff']), 0)
    def test_unlisted_copy_and_deleted_poster_fail(self):
        del self.doc['artifacts']['publishing_copy']
        (self.root/'poster_3x4.png').unlink()
        self.assertEqual(len(self.run_check()['errors']),2)
    def test_modified_artifact_fails(self):
        (self.root/'video.mp4').write_text('different video fixture')
        self.assertFalse(self.run_check()['complete'])
    def test_wrong_ratio_even_with_new_hash_fails(self):
        p=self.root/'poster_3x4.png';Image.new('RGB',(160,90)).save(p);self.bind('poster_3x4',p)
        self.assertFalse(self.run_check()['complete'])
    def test_missing_like_follow_not_satisfied_by_comment(self):
        p=self.root/'script.txt';p.write_text('欢迎评论区留言');self.bind('script',p)
        self.doc['text_requirements']=[{'id':x,'role':'script','any_of':[x]} for x in ['点赞','关注','留言']]
        self.assertEqual(len(self.run_check()['errors']),2)
        p.write_text('欢迎留言 关注 点赞');self.bind('script',p)
        self.assertTrue(self.run_check()['complete'])
    def test_poster_requires_bound_generation_inputs(self):
        del self.doc['artifacts']['poster_16x9']['generation']
        self.assertIn('poster_16x9: missing imagegen provenance', self.run_check()['errors'])
        self.bind('poster_16x9', self.root/'poster_16x9.png')
        (self.root/'prompt.txt').write_text('changed prompt')
        self.assertFalse(self.run_check()['complete'])
    def test_scoped_copy_only(self):
        self.doc={'schema_version':1,'profile':'custom','required':['publishing_copy'],'scope_reason':'User requested copy only','scope_basis':{'kind':'explicit_partial_request','request':'Only update the publishing copy'},'artifacts':{'publishing_copy':self.doc['artifacts']['publishing_copy']}}
        self.assertTrue(self.run_check()['complete'])
    def test_omission_requires_actual_basis(self):
        del self.doc['artifacts']['audio'];self.doc['omissions']={'audio':{'reason':'not needed'}}
        with self.assertRaises(ValueError):self.run_check()
        self.doc['omissions']['audio']['basis']='User requested video only, no separate WAV'
        self.assertTrue(self.run_check()['complete'])
    def test_report_cannot_overwrite_manifest_or_artifact(self):
        self.run_check();original=self.manifest.read_bytes()
        self.assertEqual(main([str(self.manifest),'--output',str(self.manifest)]),2)
        self.assertEqual(self.manifest.read_bytes(),original)
        self.assertEqual(main([str(self.manifest),'--output',str(self.root/'video.mp4')]),2)

    def test_revision_report_preserves_baseline_and_poster_sources(self):
        self.assertTrue(self.run_check()['complete'])
        revision = self.root / 'revision.json'
        create(self.manifest, revision, ['publishing_copy'], 'Only revise the copy')
        baseline_alias = self.root / 'baseline-link.json'
        baseline_alias.hardlink_to(self.manifest)
        inputs = [self.manifest, baseline_alias, self.root / 'prompt.txt', self.root / 'reference.png']
        before = [source.read_bytes() for source in inputs]
        for source in inputs:
            with self.subTest(source=source), redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(revision), '--output', str(source)]), 2)
                self.assertEqual([path.read_bytes() for path in inputs], before)
        report = self.root / 'report.json'
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(revision), '--output', str(report)]), 0)
        self.assertTrue(json.loads(report.read_text())['complete'])

if __name__=='__main__':unittest.main()
