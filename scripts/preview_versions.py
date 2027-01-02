# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Publish completed offline previews as numbered snapshots with one copy per asset."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from urllib.parse import quote
import tempfile
import zipfile


def file_hash(path):
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
        return digest.hexdigest()


def shared_media_target(media, root, temporary):
    """Return the common directory, or a symlink-only view for conflicting names."""
    shared = root / '共享资源'
    shared.mkdir(exist_ok=True)
    if shared.is_symlink():
        raise ValueError(f'Expected a real shared media directory: {shared}')
    bindings = {}
    conflicts = False
    for source in sorted(media.rglob('*')):
        if source.is_symlink():
            raise ValueError(f'Unresolved media link: {source}')
        if source.is_dir():
            continue
        name = source.relative_to(media)
        dest = shared / name
        # The first published meaning of every URL is immutable. A later edition
        # can reuse the name for different bytes without changing earlier URLs.
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.link(source, dest)
        except (FileExistsError, NotADirectoryError):
            if not dest.is_file() or not (source.samefile(dest) or file_hash(source) == file_hash(dest)):
                digest = file_hash(source)
                dest = shared / '.variants' / digest / name.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    os.link(source, dest)
                elif file_hash(dest) != digest:
                    raise ValueError(f'Changed shared media: {dest}')
                conflicts = True
        bindings[name.as_posix()] = dest.relative_to(root).as_posix()

    if not conflicts:
        return shared
    key = hashlib.sha256(json.dumps(bindings, sort_keys=True).encode()).hexdigest()
    index = root / '.media-views' / key
    if not index.is_dir():
        index.parent.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=temporary))
        for name, relative in bindings.items():
            link = stage / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.relpath(root / relative, (index / name).parent))
        stage.rename(index)
    return index


def migrate_media(root):
    """Consolidate an existing project's snapshots without rebuilding their contents."""
    root = Path(root).resolve(strict=True)
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        versions = sorted((p for p in root.iterdir() if re.fullmatch(r'v[1-9]\d*', p.name)),
                          key=lambda p: int(p.name[1:]))
        for version in versions:
            media = version / 'media'
            backup = version / '.media-before-sharing'
            # Resume an interrupted directory-to-link conversion.
            if backup.is_dir() and not os.path.lexists(media):
                backup.rename(media)
            if not media.is_dir():
                continue
            if media.is_symlink() and not backup.exists():
                continue
            original = backup if backup.exists() else media
            with tempfile.TemporaryDirectory(dir=root, prefix='.share-') as temp:
                target = shared_media_target(original, root, temp)
                for source in original.rglob('*'):
                    if source.is_file():
                        dest = target / source.relative_to(original)
                        if source.stat().st_size != dest.stat().st_size or file_hash(source) != file_hash(dest):
                            raise ValueError(f'Media verification failed: {source}')
                if not media.is_symlink():
                    media.rename(backup)
                    try:
                        media.symlink_to(os.path.relpath(target, version), target_is_directory=True)
                    except BaseException:
                        backup.rename(media)
                        raise
                if media.resolve() != target:
                    raise ValueError(f'Unexpected shared media link: {media}')
                shutil.rmtree(backup)
    return root / '共享资源'


def organize_city_files(root, version, temporary):
    """Keep the current city's browsing shortcuts separate from frozen version files."""
    sections = {'城市全景.html': 'overview', '全市地图.html': 'city'}
    realtime = False
    report = version / '城市前审核对.json'
    if report.is_file() and not report.is_symlink():
        try:
            info = json.loads(report.read_text(encoding='utf-8'))
            realtime = isinstance(info, dict) and info.get('mode') == 'realtime-html'
        except (ValueError, OSError):
            pass  # A hand-authored preview can keep its own supplementary report.
    groups = {
        '播放与试听': (*sections, '地名逐句试听.html'),
        '字幕与文稿': ('口播稿.md', '口播稿.txt', '中英双语字幕.srt', '英文字幕.srt'),
        '资料与核对': ('前审说明.txt', '素材与资料来源.txt', '口播资料来源.md', '地形数据署名.md',
                    '城市前审核对.json', '镜头节奏.json'),
        '技术文件': ('city-composition.mjs', 'city-edition.json', 'player.js', 'timeline.js',
                   '城市模型.glb', '运镜.json', '市区运镜.blend', '媒体说明.json', '三维库许可.txt', 'media'),
    }

    def redirect_page(target):
        # Navigate to the actual edition so HTML resolves its own scripts, audio and images.
        url = quote(target, safe='/.-#')
        return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                f'<meta http-equiv="refresh" content="0;url={url}">'
                f'<title>打开城市预览</title><a href="{url}">打开预览</a></html>\n')

    def redirect(dest, target, legacy_link=False):
        if os.path.lexists(dest):
            if not (legacy_link and dest.is_symlink() and os.readlink(dest) == 'latest/index.html'):
                return
        staged = Path(temporary) / 'redirect.html'
        staged.write_text(redirect_page(target), encoding='utf-8')
        staged.replace(dest)

    (root / '分享包').mkdir(exist_ok=True)
    redirect(root / 'index.html', 'latest/index.html', legacy_link=True)
    for group, names in groups.items():
        folder = root / '配套文件' / group
        for name in names:
            dest = folder / name
            target = os.path.relpath(root / 'latest' / name, folder)
            fragment = None
            if name in sections:
                section = os.path.relpath(root / 'latest' / 'index.html', folder) + '#' + sections[name]
                fragment = section if realtime else None
                # Replace only an exact shortcut generated by the other player.
                old_target = target if realtime else section
                if dest.is_file() and not dest.is_symlink() and dest.stat().st_size < 2048:
                    if dest.read_bytes() == redirect_page(old_target).encode('utf-8'):
                        dest.unlink()
            if not fragment and not (version / name).exists():
                if dest.is_symlink() and os.readlink(dest) == target:
                    dest.unlink()
                elif name.endswith('.html') and not dest.is_symlink() and dest.is_file():
                    if dest.read_bytes() == redirect_page(target).encode('utf-8'):
                        dest.unlink()
                continue
            folder.mkdir(parents=True, exist_ok=True)
            if name.endswith('.html'):
                redirect(dest, fragment or target)
            elif not os.path.lexists(dest):
                dest.symlink_to(target)
            old = root / name
            if old.is_symlink() and os.readlink(old) == f'latest/{name}':
                old.unlink()
    # Keep the API pointer available while Finder shows the main index and version folders.
    latest = root / 'latest'
    if latest.is_symlink() and hasattr(os, 'lchflags'):
        os.lchflags(latest, latest.lstat().st_flags | stat.UF_HIDDEN)


def selected_city_version(version):
    """A numbered city review cannot resolve to latest or to a different edition."""
    requested = Path(version).name
    if not re.fullmatch(r'v[1-9]\d*', requested):
        raise ValueError('请选择已核对的 vN 城市前审')
    version = Path(version).resolve(strict=True)
    if version.name != requested:
        raise ValueError('实际版本号与所选的 vN 城市前审不一致')
    return version


def share_city_version(version, output):
    """Write the portable copy from the immutable edition's file list, never the whole shared pool."""
    version = selected_city_version(version)
    output = Path(output).resolve()
    if output.suffix.lower() != '.zip' or output.is_relative_to(version):
        raise ValueError('分享包须为版本目录外的 ZIP')
    if output.exists():
        raise FileExistsError(output)
    files = {}
    edition = version / 'city-edition.json'
    manifest = version / 'delivery.json'
    if edition.is_symlink() or manifest.is_symlink():
        raise ValueError('分享清单须保存在所选版本内，不能使用软链接')
    if edition.is_file():
        files.update(json.loads(edition.read_text())['hashes'])
    else:
        artifacts = json.loads(manifest.read_text())['artifacts']
        for role, item in artifacts.items():
            if role in ('preview', 'player', 'timeline') or role.startswith('preview_media/'):
                files[item['path']] = item['sha256']
        if (version/'media').exists() and not any(name.startswith('media/') for name in files):
            raise ValueError('此版分享清单缺少媒体文件列表')
    if 'index.html' not in files:
        raise ValueError('此版分享清单缺少 index.html')
    if edition.is_file() and manifest.is_file() and json.loads(manifest.read_text()).get('city_roam'):
        from check_delivery import check
        if not check(manifest)['complete']:
            raise ValueError('交付清单与本版文件不一致')
        files['city-edition.json']=file_hash(edition)
        files['delivery.json']=file_hash(manifest)
        entries=()
    else:
        entries=version.iterdir()
    for entry in entries:
        if entry.name.startswith('.') or entry.name in ('media', 'delivery.json') or entry.suffix.lower()=='.zip':
            continue
        if entry.is_symlink() and not entry.resolve(strict=True).is_relative_to(version):
            raise ValueError(f'配套文件不在所选版本内：{entry.name}')
        for file in ([entry] if entry.is_file() else entry.rglob('*')):
            if file.is_file() and not any(part.startswith('.') for part in file.relative_to(version).parts):
                files.setdefault(file.relative_to(version).as_posix(), None)
    output.parent.mkdir(parents=True, exist_ok=True)
    shared = version.parent / '共享资源'
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp)/'preview.zip'
        with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=1) as bundle:
            for name, expected in sorted(files.items()):
                relative = Path(name)
                if not relative.parts or relative.is_absolute() or '..' in relative.parts:
                    raise ValueError(f'版本清单路径越界：{name}')
                source = (version / relative).resolve(strict=True)
                media = relative.parts[0] == 'media'
                if media and not expected:
                    raise ValueError(f'媒体文件缺少本版哈希：{name}')
                if not source.is_relative_to(version) and not (
                        media and not shared.is_symlink() and source.is_relative_to(shared)):
                    raise ValueError(f'文件不在所选版本或共享媒体内：{name}')
                digest = hashlib.sha256()
                with source.open('rb') as src, bundle.open(name, 'w', force_zip64=True) as dst:
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        digest.update(block)
                        dst.write(block)
                if expected and digest.hexdigest() != expected:
                    raise ValueError(f'此版文件内容已改变：{name}')
        os.link(archive, output)
    return output


def organize_city_preview(root):
    root = Path(root).resolve(strict=True)
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        version = (root / 'latest').resolve(strict=True)
        if version.parent != root or not re.fullmatch(r'v[1-9]\d*', version.name) or not (version / 'index.html').is_file():
            raise ValueError('请选择带编号版本的城市前审根目录')
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            organize_city_files(root, version, temporary)


def check_player_layout(directory):
    template = Path(__file__).resolve().parents[1] / 'assets/remotion/review-player.html'
    if (directory / 'index.html').read_bytes() != template.read_bytes():
        raise ValueError('视频前审请使用 buildHtmlPreview 的公共播放器模板，画面通过 compositionEntry 定制。')
    player = directory / 'player.js'
    timeline = directory / 'timeline.js'
    if not player.is_file() or not timeline.is_file() or not timeline.stat().st_size:
        raise ValueError('公共播放器缺少 player.js 或 timeline.js')
    bundle = player.read_text(encoding='utf-8')
    if not all(token in bundle for token in ('synced-playback', 'transport', '字幕导航')):
        raise ValueError('player.js 缺少公共播放控件或字幕导航，请用 buildHtmlPreview 重新生成预览。')


def publish(ready, root, *, city=False, require_player=False, disposable_city_stage=False):
    """Publish a snapshot. Editable inputs always keep their own inodes.

    Only the city compiler owns a throwaway, completed review directory.
    Once all writers have exited it can hand over its private files instead
    of briefly allocating another copy of every large video and model.
    """
    ready, root = Path(ready).resolve(), Path(root).resolve()
    if disposable_city_stage and not (
        ready.name == 'review' and ready.parent.name.startswith('.city-review-')
        and ready.parent.parent == root.parent and (ready / 'city-edition.json').is_file()
    ):
        raise ValueError('Expected a disposable city compiler staging directory')
    if not (ready / 'index.html').is_file():
        raise ValueError('Missing preview index.html')
    if require_player:
        check_player_layout(ready)
    root.mkdir(parents=True, exist_ok=True)
    if root.is_relative_to(ready) or ready == root:
        raise ValueError('Preview staging and destination must be separate')
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        latest = root / 'latest'
        if latest.exists() and not latest.is_symlink():
            raise FileExistsError(latest)
        numbers = [int(p.name[1:]) for p in root.iterdir() if re.fullmatch(r'v[1-9]\d*', p.name)]
        lock.seek(0)
        previous = int(lock.read().strip() or 0)
        serial = max([previous, *numbers]) + 1
        version = root / f'v{serial}'
        with tempfile.TemporaryDirectory(dir=root, prefix='.publish-') as temp:
            stage = Path(temp) / 'version'
            stage.mkdir()
            pool = root / '.assets'
            pool.mkdir(exist_ok=True)
            artifacts = {}
            entry_roles = {'index.html': 'preview', 'player.js': 'player', 'timeline.js': 'timeline'}
            # Handing over a new file changes its parent directory.
            for source in list(ready.rglob('*')):
                relative = source.relative_to(ready)
                dest = stage / relative
                if source.is_symlink():
                    raise ValueError(f'Unresolved preview link: {source}')
                if source.is_dir():
                    dest.mkdir(exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with source.open('rb') as src:
                    digest = hashlib.sha256()
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        digest.update(block)
                    blob = pool / digest.hexdigest()
                    if not blob.exists():
                        # Only new bytes are copied to storage. Pool inodes are independent
                        # of editable project files, and shared links are read-only.
                        candidate = Path(temp) / 'asset'
                        info = os.fstat(src.fileno())
                        if (disposable_city_stage and info.st_nlink == 1
                                and stat.S_ISREG(info.st_mode) and info.st_dev == stage.stat().st_dev):
                            source.rename(candidate)
                        else:
                            src.seek(0)
                            with candidate.open('wb') as dst:
                                shutil.copyfileobj(src, dst, 1024 * 1024)
                        candidate.chmod(0o444)
                        candidate.rename(blob)
                os.link(blob, dest)
                name = relative.as_posix()
                role = entry_roles.get(name)
                if relative.parts[0] == 'media':
                    role = 'preview_media/' + name.removeprefix('media/')
                if role:
                    artifacts[role] = {'path': name, 'sha256': digest.hexdigest()}
            # Use paths within the immutable edition, not the moving latest alias.
            # An authored manifest can carry additional route-specific checks.
            baseline = stage / 'delivery.json'
            if not baseline.exists():
                baseline.write_text(json.dumps({
                    'schema_version': 1, 'profile': 'html_preview',
                    'artifacts': artifacts, 'required': ['preview'],
                }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            media = stage / 'media'
            if media.is_dir():
                target = shared_media_target(media, root, temp)
                shutil.rmtree(media)
                media.symlink_to(os.path.relpath(target, version), target_is_directory=True)
            stage.rename(version)
            pointer = Path(temp) / 'latest'
            pointer.symlink_to(version.name)
            pointer.replace(latest)
            if city or (version / 'city-edition.json').is_file():
                organize_city_files(root, version, temp)
            else:
                for item in version.iterdir():
                    alias = root / item.name
                    if not os.path.lexists(alias) and item.name != 'latest':
                        alias.symlink_to(Path('latest') / item.name)
            lock.seek(0)
            lock.truncate()
            lock.write(str(serial))
            lock.flush()
            os.fsync(lock.fileno())
            # Versions removed by the author no longer need cache-only blobs.
            for blob in pool.iterdir():
                if re.fullmatch(r'[a-f0-9]{64}', blob.name) and blob.stat().st_nlink == 1:
                    blob.unlink()
        return version / 'index.html'


if __name__ == '__main__':
    import sys
    print(publish(*sys.argv[1:]))
