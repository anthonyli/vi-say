# SPDX-License-Identifier: Apache-2.0
"""Freeze a portable review with the same editorial material as its film."""

import json
import re
import shutil

from city_blender import export
from preview_versions import file_hash

ROLES = {
    'index.html': 'preview',
    'timeline.js': 'timeline',
    'player.js': 'player',
    'city-composition.mjs': 'composition',
    'city-edition.json': 'sealed_files',
    '城市全景.html': 'panorama',
    '城市模型.glb': 'model',
    '市区运镜.blend': 'blend',
    '运镜.json': 'cameras',
    '镜头节奏.json': 'shots',
    '城市前审核对.json': 'editorial',
    '素材与资料来源.txt': 'sources',
    '地名逐句试听.html': 'pronunciation',
    '口播稿.txt': 'script',
    '中英双语字幕.srt': 'captions',
    '英文字幕.srt': 'en',
    '媒体说明.json': 'model_index',
    '三维库许可.txt': 'licenses',
    '纯旁白.wav': 'voice_only',
    'media/narration.wav': 'audio',
}


def write_json(file, obj):
    file.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def bind_render(baseline, release):
    """Promote the copy that travelled with this export, without looking in neighbouring editions."""
    if baseline.parent.name != '三维漫游':
        return
    root = baseline.parent.parent
    audit = root / '成片核对.json'
    report = json.loads(audit.read_text(encoding='utf-8'))
    version = root.name
    name = f'城市正片-{version}.mp4'
    items = release['artifacts']
    if (
        not re.fullmatch(r'v[1-9]\d*', version)
        or report.get('version') != version
        or report.get('filename') != name
        or report.get('edition') != items['sealed_files']['sha256']
        or report.get('sha256') != file_hash(root / name)
    ):
        raise ValueError('城市成片核对记录与本次选定的三维版本不一致')
    items['video'] = dict(path=str(root / name), sha256=report['sha256'])
    items['city_audit'] = dict(path=str(audit), sha256=file_hash(audit))
    release['required'].append('city_audit')


def check_render(items, audit):
    report = json.loads(audit.read_text(encoding='utf-8'))
    return (
        bool(report.get('sha256') and report.get('edition'))
        and report['sha256'] == items.get('video', {}).get('sha256')
        and report['edition'] == items.get('sealed_files', {}).get('sha256')
    )


def finalize(ready, doc, raw, report, plan, *, dry=None):
    from check_delivery import check
    from city_series import current, rendered

    if current(plan):
        report['roam']['rendered'] = rendered(ready, doc)
    blend = plan.get('blender', 'auto')
    if blend not in ('auto', True, False):
        raise ValueError('blender 选 auto、true 或 false')
    report['roam']['blender'] = bool(
        blend and export(ready, ready / '市区运镜.blend', required=blend is True, building=True)
    )
    if dry is not None:
        shutil.copyfile(dry, ready / '纯旁白.wav')
    (ready / '口播稿.txt').write_text('\n'.join(c['text'] for c in raw) + '\n', encoding='utf-8')
    write_json(ready / '城市前审核对.json', report)
    write_json(
        ready / '媒体说明.json',
        dict(
            city=doc['roam']['city'],
            attribution=doc['roam']['attribution'],
            models=[
                dict(
                    label=s['label'],
                    file='media/' + s['model'],
                    source=s['credit'],
                    start=s['start'],
                    end=s['end'],
                    views=len(s['views']),
                )
                for s in doc['shots']
                if s.get('model')
            ],
            basis='三维示意。地形、楼高与街道仅用于讲述位置关系。',
            rights=report.get('rights', []),
        ),
    )
    edition = ready / 'city-edition.json'
    lock = json.loads(edition.read_text(encoding='utf-8'))
    for item in ready.iterdir():
        if item.is_file() and item != edition:
            lock['hashes'][item.name] = file_hash(item)
    write_json(edition, lock)
    artifacts = {}
    for name, digest in {**lock['hashes'], edition.name: file_hash(edition)}.items():
        role = ROLES.get(name, 'preview_media/' + name.removeprefix('media/'))
        artifacts[role] = dict(path=name, sha256=digest)
    required = list(artifacts)
    manifest = ready / 'delivery.json'
    write_json(
        manifest,
        dict(
            schema_version=1,
            profile='html_preview',
            title=doc['title'],
            duration=doc['duration'],
            fps=doc['fps'],
            required=required,
            artifacts=artifacts,
            city_roam=dict(scope=doc['scope'], rights=report.get('rights', [])),
        ),
    )
    result = check(manifest)
    if not result['complete']:
        raise ValueError('城市预览不完整 ' + str(result['errors']))
