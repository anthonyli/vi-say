#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Check delivery completeness and exact files, not visual/audio acceptance."""
import argparse
import hashlib
import json
import subprocess
import tempfile
import wave
from pathlib import Path
from urllib.parse import quote

from audio_timing import ffmpeg
from path_safety import same_path

SELF_MEDIA = ('video', 'audio', 'script', 'captions', 'poster_16x9',
              'poster_4x3', 'poster_3x4', 'publishing_copy', 'delivery_note')
PUBLISHING_COPY_FORMAT = 'titled-zh-text'
RELEASE_VIDEO_ERROR = 'video: expected a final MP4 with a video stream'
RATIOS = {'poster_16x9': 16/9, 'poster_4x3': 4/3, 'poster_3x4': 3/4}
HANDOFF_LABELS = {
    'video': '成片', 'publishing_copy': '发布文案', 'poster_16x9': '16:9 海报',
    'poster_4x3': '4:3 海报', 'poster_3x4': '3:4 海报', 'audio': '独立音轨',
    'script': '口播稿', 'captions': '字幕', 'delivery_note': '交付说明', 'preview': 'HTML 预览',
}


def is_release_video(path):
    """Check the container and a video packet without decoding the entire release."""
    if path.suffix.lower() != '.mp4':
        return False
    with path.open('rb') as stream:
        header = stream.read(12)
    # FFmpeg's MP4 demuxer also accepts QuickTime movies.
    if header[4:8] != b'ftyp' or header[8:12] == b'qt  ':
        return False
    probe = subprocess.run([ffmpeg(), '-nostdin', '-v', 'error', '-abort_on', 'empty_output',
                            '-f', 'mp4', '-i', str(path), '-map', '0:V:0', '-c', 'copy',
                            '-frames:v', '1', '-f', 'null', '-'], capture_output=True)
    return probe.returncode == 0


def check(manifest, *, report_path=None, require_mp4=False):
    manifest = Path(manifest).resolve()
    doc = json.loads(manifest.read_text(encoding='utf-8'))
    if doc.get('schema_version') != 1:
        raise ValueError('schema_version must be 1')
    profile = doc.get('profile')
    if profile not in ('self_media_narrated', 'html_preview', 'custom'):
        raise ValueError('Unknown delivery profile')
    required = doc.get('required', [])
    if not isinstance(required, list) or not all(isinstance(x, str) and x for x in required):
        raise ValueError('required must be a list of role names')
    if profile == 'self_media_narrated':
        required = list(dict.fromkeys([*SELF_MEDIA, *required]))
    elif profile == 'html_preview':
        required = list(dict.fromkeys(['preview', *required]))
    elif not required:
        raise ValueError('custom requires a nonempty role list')
    if profile == 'custom' and not str(doc.get('scope_reason', '')).strip():
        raise ValueError('custom requires scope_reason from the actual task')
    if profile == 'custom':
        basis = doc.get('scope_basis', {})
        if (not isinstance(basis, dict) or basis.get('kind') not in
                ('explicit_partial_request', 'standalone_artifact') or
                not str(basis.get('request', '')).strip()):
            raise ValueError('custom requires scope_basis with the actual partial request; an implementation route cannot narrow delivery')
    items = doc.get('artifacts')
    omissions = doc.get('omissions', {})
    if not isinstance(items, dict) or not isinstance(omissions, dict):
        raise ValueError('artifacts and omissions must be objects')
    errors, records, excluded = [], [], []
    # Older city releases predate the versioned template. Apply its cover evidence
    # contract to a promoted city edition while keeping old manifests verifiable.
    versioned_city = any(isinstance(items.get(role), dict) and items[role].get('path') and
                         (manifest.parent / items[role]['path']).parent.joinpath('city-edition.json').is_file()
                         for role in ('preview', 'timeline'))
    protected_paths = {manifest}
    revision = doc.get('revision')
    if isinstance(revision, dict) and revision.get('baseline'):
        protected_paths.add(manifest.parent / revision['baseline'])
    from revise_delivery import validate as validate_revision
    errors.extend(validate_revision(doc, manifest.parent))
    for role, reason in omissions.items():
        if role not in required or not isinstance(reason, dict) or not reason.get('reason') or not reason.get('basis'):
            raise ValueError('Each omission needs a required role, reason and task/user basis')
        if role in items:
            raise ValueError(f'{role}: cannot both deliver and omit')
        excluded.append({'role': role, **reason})
    for role in dict.fromkeys([*required, *items]):
        if role in omissions:
            continue
        item = items.get(role)
        if not isinstance(item, dict) or not item.get('path'):
            errors.append(f'{role}: missing artifact');continue
        path = (manifest.parent / item['path']).resolve()
        protected_paths.add(path)
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f'{role}: missing or empty file');continue
        h = hashlib.sha256()
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):h.update(block)
        digest = h.hexdigest()
        if item.get('sha256') != digest:
            errors.append(f'{role}: SHA256 missing or changed')
        if role == 'video' and (profile == 'self_media_narrated' or require_mp4):
            if Path(item['path']).suffix.lower() != '.mp4' or not is_release_video(path):
                errors.append(RELEASE_VIDEO_ERROR)
        if role == 'city_audit' and doc.get('city_roam'):
            from city_release import check_render
            if not check_render(items, path):
                errors.append('city_audit: 城市正片与所选三维版本不一致')
        if role == 'publishing_copy' and item.get('format') == PUBLISHING_COPY_FORMAT:
            if path.name != '发布文案.txt':
                errors.append('publishing_copy: expected 发布文案.txt')
            try:
                lines = path.read_text(encoding='utf-8-sig').splitlines()
            except UnicodeDecodeError:
                lines = []
            if (len(lines) < 3 or not lines[0].startswith('标题：') or not lines[0][3:].strip()
                    or lines[1].strip() or not any(line.strip() for line in lines[2:])):
                errors.append('publishing_copy: expected UTF-8 text with 标题：<title>, blank line and body')
        if role in RATIOS:
            generation = item.get('generation', {})
            if versioned_city and profile == 'self_media_narrated':
                refs = generation.get('references', [])
                subjects = generation.get('subjects', [])
                if (generation.get('ratio') != role.removeprefix('poster_') or not generation.get('city')
                        or len(subjects) != 2 or not all(subjects) or len(refs) < 2
                        or len({r.get('sha256') for r in refs}) < 2):
                    errors.append(f'{role}: 城市海报缺少本城实物参考或主体，使用 city-poster 生成对应画幅')
            if generation.get('method') != 'imagegen':
                errors.append(f'{role}: missing imagegen provenance')
            else:
                inputs = [generation.get('prompt', {})] + generation.get('references', [])
                if not generation.get('references'):
                    errors.append(f'{role}: missing style references')
                for source in inputs:
                    source_path = manifest.parent / source.get('path', '')
                    if source.get('path'):
                        protected_paths.add(source_path)
                    if (not source_path.is_file() or not source.get('sha256') or
                            hashlib.sha256(source_path.read_bytes()).hexdigest() != source['sha256']):
                        errors.append(f'{role}: prompt/reference missing or changed')
            from PIL import Image
            try:
                with Image.open(path) as im:
                    w, height = im.size;im.verify()
                if abs(w / height / RATIOS[role] - 1) > .02:
                    errors.append(f'{role}: wrong image aspect ratio {w}x{height}')
            except (OSError, ValueError) as exc:
                errors.append(f'{role}: unreadable image: {exc}')
        records.append({'role': role, 'path': str(path), 'sha256': digest, 'bytes': path.stat().st_size})
    for requirement in doc.get('text_requirements', []):
        if not isinstance(requirement, dict):raise ValueError('Invalid text requirement')
        role, choices = requirement.get('role'), requirement.get('any_of')
        if not isinstance(role, str) or not isinstance(choices, list) or not choices or not all(isinstance(x, str) and x.strip() for x in choices):
            raise ValueError('Text requirement needs role and nonempty any_of')
        item = items.get(role)
        if not item:
            errors.append(f'{role}: text requirement has no artifact');continue
        path = (manifest.parent / item['path']).resolve()
        if not path.is_file():continue
        content = path.read_text(encoding='utf-8')
        if not any(x in content for x in choices):
            errors.append(f'{role}: missing required text {requirement.get("id", choices)}')
    if 'recorded_edit' in doc:
        from check_recorded_edit import check as check_edit
        if doc['recorded_edit']:
            protected_paths.add(manifest.parent / doc['recorded_edit'])
        video = items.get('video', {}).get('path')
        captions = items.get('captions', {}).get('path')
        if not doc['recorded_edit'] or not video or not captions:
            errors.append('recorded_edit: needs a plan, rendered MP4 and bilingual SRT')
        else:
            try:
                edit = check_edit(manifest.parent / doc['recorded_edit'],
                                  manifest.parent / video, manifest.parent / captions,
                                  protected_paths=protected_paths if report_path is not None else None)
                errors.extend(f'recorded_edit: {error}' for error in edit['errors'])
            except (ValueError, TypeError, KeyError, OSError, wave.Error) as error:
                errors.append(f'recorded_edit: {error}')
    if doc.get('recorded_story'):
        from check_recorded_story import check as check_story
        from revise_delivery import digest
        timeline_path = manifest.parent / doc['recorded_story']
        timeline = json.loads(timeline_path.read_text())
        protected_paths.update((timeline_path, timeline_path.parent / timeline['audioFile'],
                                timeline_path.parent / 'public' / timeline['video']))
        story = check_story(timeline_path, verify_video=True)
        errors.extend(f'recorded_story: {error}' for error in story['errors'])
        if items.get('audio') and digest(timeline_path.parent / timeline['audioFile']) != items['audio']['sha256']:
            errors.append('recorded_story: narration differs from delivered audio')
        video = items.get('video', {})
        if not video.get('path'):
            errors.append('recorded_story: missing final video')
        else:
            with tempfile.TemporaryDirectory(prefix='vi-say-audio-check-') as temporary:
                wav = Path(temporary) / 'export.wav'
                run = subprocess.run([ffmpeg(), '-nostdin', '-v', 'error',
                    '-i', str((manifest.parent / video['path']).resolve()), '-map', '0:a:0',
                    '-vn', '-c:a', 'pcm_s16le', str(wav)], capture_output=True, text=True)
                if run.returncode:
                    errors.append('recorded_story: final video audio cannot be decoded')
                else:
                    exported = check_story(timeline_path, audio_override=wav)
                    errors.extend(f'exported_audio: {error}' for error in exported['errors'])
    if report_path is not None:
        for source in protected_paths:
            if same_path(report_path, source):
                raise ValueError(f'Report cannot overwrite a delivery input: {source}')
    return {'schema_version': 1, 'manifest': str(manifest), 'profile': profile,
            'complete': not errors, 'quality_assessed': False, 'publication_assessed': False,
            'artifacts': records, 'omissions': excluded, 'errors': errors}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('manifest', type=Path)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--handoff', action='store_true',
                    help='List checked files for a full narrated release, including publishing copy')
    args = ap.parse_args(argv)
    try:
        result = check(args.manifest, report_path=args.output)
        if args.handoff and result['profile'] != 'self_media_narrated':
            raise ValueError('完整发布交付需要正式清单。HTML 前审用 promote-delivery 转入正式阶段，单项委托用 check-delivery 检查原范围。')
        copy_text = ''
        if args.handoff and result['complete']:
            paths = {row['role']: Path(row['path']) for row in result['artifacts']}
            copy_file = paths.get('publishing_copy')
            if copy_file and copy_file.suffix.lower() == '.txt' and copy_file != paths.get('script'):
                copy_text = copy_file.read_text(encoding='utf-8-sig').strip()
                if not copy_text:
                    result['errors'].append('publishing_copy: publishing text is blank')
                    result['complete'] = False
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        if args.handoff and result['complete']:
            labels = dict(HANDOFF_LABELS)
            if json.loads(args.manifest.read_text(encoding='utf-8')).get('city_roam'):
                labels.update(panorama='三维漫游', model='城市模型', blend='市区运镜工程',
                              en='英文字幕', pronunciation='地名逐句试听', city_audit='成片核对')
            for role, label in labels.items():
                if role in paths:
                    print(f'- [{label}]({quote(str(paths[role]), safe="/:")})')
            print('\n文件检查通过。听审情况见本期实际记录。')
            if copy_text:
                print('\n' + copy_text)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['complete'] else 1
    except (OSError, ValueError, TypeError, KeyError, ImportError, wave.Error) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
