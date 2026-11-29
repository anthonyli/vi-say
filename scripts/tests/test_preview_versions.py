# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import concurrent.futures
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from preview_versions import publish
from pronunciation import prepare
from city_editorial import check_opening_invitation, script_coverage


class PreviewVersions(unittest.TestCase):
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

    def test_years_and_episode_constraints(self):
        result=prepare('二〇一四年与2024年。',{})
        self.assertEqual(result['spoken_text'],'二零一四年与二零二四年。')
        self.assertIn('二零一四年',result['sample_text'])
        rows=[{'text':'这位朋友想做三维。'}]
        plan={'scope':'excerpt','opening_mentions':['三维'],'forbidden_mentions':['本期隐去姓名']}
        check_opening_invitation(plan,[rows[0]['text']])
        with self.assertRaisesRegex(ValueError,'开场'):check_opening_invitation(plan,['这位朋友的家乡。'])
        with self.assertRaisesRegex(ValueError,'禁用'):script_coverage(plan,[{'text':'本期隐去姓名'}],{})
