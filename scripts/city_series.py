# SPDX-License-Identifier: Apache-2.0
"""Checks shared by the script, interactive first look and final city review."""

import json

from city_cycles import settings
from city_editorial import compact, cue_index
from city_roam import check_stills, intro_at

STANDARD = 'immersive-v1'


def current(plan):
    """Leave previously authored editions and deliberately shorter formats reproducible."""
    if 'series_standard' not in plan:
        return False
    if plan['series_standard'] != STANDARD:
        raise ValueError('无法识别 series_standard，请核对建项模板')
    return plan.get('scope', 'full') == 'full'


def text(value):
    return isinstance(value, str) and bool(compact(value))


def storyboard(plan, rows, ids):
    """Catch missing scenes before recording. Geometry and sound are checked once available."""
    shots = plan['shots']
    intro = intro_at(shots)
    if plan.get('map_mode', '3d') != '3d':
        raise ValueError('完整系列需使用三维地图 map_mode: 3d')
    if (plan.get('intro_style', 'relief') != 'relief' or plan.get('intro_video')) and not text(plan.get('intro_override')):
        raise ValueError('沿用金色飞弧 relief。仅当本期明确指定其他片头时填写 intro_override 说明')
    check_stills(plan)
    if any('video' in s for s in shots) and plan.get('allow_video') is not True:
        raise ValueError('独立视频会中断三维漫游。明确要求插入视频时设 allow_video: true')
    cut = plan.get('match_cut')
    if (not isinstance(cut, list) or len(cut) != 3 or
            not all(isinstance(c, dict) and text(c.get('model')) and text(c.get('cue')) for c in cut)
            or len({c['model'] for c in cut}) != 3):
        raise ValueError('match_cut 需要三件不同的本地实物，每件独立绑定口播 cue 和模型')
    if not isinstance(plan.get('match_arcs'), list) or len(plan['match_arcs']) != 2:
        raise ValueError('match_arcs 需要两道实物之间的交接弧')
    after = shots[intro + 1:]
    if (len(after) < 2 or after[0].get('role') != 'overview'
            or not (after[0].get('map') == 'region' or after[0].get('model'))
            or sum(s.get('role') == 'overview' for s in shots) != 1
            or after[1].get('map') != 'local'):
        raise ValueError('三件实物后须先有一镜主城全景 role: overview，再用 map: local 进入首站')
    order = [cue_index(ids, s.get('cue')) for s in [*cut, *after[:2]]]
    if any(a >= b for a, b in zip(order, order[1:])):
        raise ValueError('请按三件实物、主城全景、首站顺序安排五句口播')
    features = [s for s in shots if 'featured_view' in s]
    if len(features) != 1 or features[0] not in after[2:] or not features[0].get('model'):
        raise ValueError('请在进城后的一个独立三维场景设置 featured_view，供观众从全景直接进入')
    scene = features[0]
    view = scene['featured_view']
    if not isinstance(view, dict) or not text(view.get('label')):
        raise ValueError('featured_view 需要本城有辨识度的入口名 label')
    mention = view.get('mention', view['label'])
    end = cue_index(ids, plan['ending'].get('cue')) if plan.get('ending') else len(rows)
    at = cue_index(ids, scene.get('cue'))
    if not order[-1] <= at < end:
        raise ValueError('特色场景的镜头须落在沿途正文内')
    # A preceding establishing shot can name the scene before the close-up.
    # Do not let an unrelated mention at another stop satisfy this check.
    n = after.index(scene)
    previous = after[n-1]
    start = cue_index(ids, previous['cue']) if 'cue' in previous else at
    if n + 1 < len(after) and 'cue' in after[n+1]:
        end = min(end, cue_index(ids, after[n+1]['cue']))
    elif n + 1 < len(after):
        end = at + 1
    body = compact(''.join(c['text'] for c in rows[max(order[-1], start):end]))
    if not text(mention) or compact(mention) not in body:
        raise ValueError('请在沿途正文的特色镜头或前一镜讲到它。入口用简称时请用 featured_view.mention 对应原文')


def architecture(spec, shots, *, proof=False, live=False):
    """Require an actual placed landmark and at least one calibrated close-up."""
    if not spec.get('city_glb') and not spec.get('street_models'):
        raise ValueError('主城缺地标，请用 street_models 把本城建筑放回街区，或提供已配准的 city_glb')
    body = shots[next(i for i, s in enumerate(shots) if s.get('map') == 'local') + 1:]
    heroes = [s for s in body if s.get('model') and (s.get('poses') if live else 'cycles' in s)]
    if not heroes:
        if live:
            raise ValueError('至少一处当地建筑需要独立模型和起止机位')
        raise ValueError('至少一处当地建筑需要独立模型、起止机位和 cycles 精渲')
    sites = spec.get('street_models', [])
    def placed(shot):
        if spec.get('city_glb'):
            return text(shot.get('landmark'))
        return any(
            isinstance(site, dict) and text(site.get('label')) and (
                site['label'] == shot.get('landmark')
                or compact(site['label']) in compact(shot.get('label') or '')
                or site.get('model') == shot['model'])
            for site in sites
        )

    buildings = [s for s in heroes if placed(s)]
    if not buildings:
        raise ValueError('近景缺少街区地标，请在建筑镜头的 landmark 填写街区里的建筑名称')
    if not any(s.get('height_check') or text(s.get('scale_note')) for s in buildings):
        raise ValueError('重点近景需要 height_check 校高，查不到尺寸时用 scale_note 写明比例依据与示意范围')
    for s in heroes:
        if not live and settings(s['cycles'])['width'] < 1920 and not proof:
            raise ValueError('完整片的建筑近景需以至少 1920 像素宽渲染，低分辨率试镜请使用 --cycles-proof')
    return dict(standard=STANDARD, feature=next(s['featured_view']['label'] for s in body if 'featured_view' in s),
                buildings=[s.get('label') for s in buildings],
                closeups=[dict(label=s.get('label'), scale=s.get('height_check') or s.get('scale_note'))
                          for s in heroes])


def rendered(ready, doc):
    """Reconcile the planned renderers with the takes actually baked into the movie."""
    log = json.loads((ready / '运镜.json').read_text(encoding='utf-8'))
    rows = log['audit']
    by_index = {row['index']: row for row in rows}
    expected = {i: s for i, s in enumerate(doc['shots']) if s.get('roam')}
    if log['fps'] != doc['fps'] or len(rows) != len(by_index) or by_index.keys() != expected.keys():
        raise ValueError('运镜记录与本期三维镜头或帧率不一致')
    shots = frames = 0
    for i, shot in expected.items():
        take = by_index[i]
        count = shot['last'] - shot['first']
        if (take['frames'] != count or take['file'] != shot['file'] or take.get('model') != shot.get('model')
                or bool(take.get('cycles')) != bool(shot.get('cycles'))):
            raise ValueError(f'第 {i} 镜的模型、帧数或 Cycles 精渲记录不符，请续渲后再交付')
        if take.get('cycles'):
            shots += 1
            frames += count
    return dict(cycles_shots=shots, cycles_frames=frames, webgl_shots=len(rows) - shots)
