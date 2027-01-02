#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

"""Archive selected deliverables, verify them, then remove inventoried work copies."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime
import fnmatch
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import stat
import tempfile
from urllib.parse import unquote, urlsplit
import zipfile
from zoneinfo import ZoneInfo

import prompt_store


KINDS = {
    'video': {'.mp4', '.mov', '.webm'}, 'audio': {'.wav', '.mp3', '.m4a', '.flac'},
    'poster': {'.png', '.jpg', '.jpeg', '.webp', '.svg'}, 'captions': {'.srt', '.vtt'},
    'script': {'.txt', '.md'}, 'copy': {'.txt', '.md'}, 'document': {'.txt', '.md', '.pdf', '.html'},
    'prompt': {'.txt', '.md', '.json'},
    'preview': {'.html', '.js', '.mjs', '.json', '.css', '.glb', '.wav', '.m4a', '.mp3',
                '.mp4', '.webm', '.png', '.jpeg', '.jpg', '.webp', '.svg'},
}
RESOURCES = {'.ttf', '.otf', '.woff', '.woff2', '.safetensors', '.onnx', '.rnnn'}
RESERVED = {'README.md', 'SHA256SUMS.txt'}
PLAN_SCHEMA = 5


def manifest_schema():
    """Describe manifest structure; filesystem and content invariants are checked by plan."""
    text = {'type': 'string', 'minLength': 1}
    def array(items):
        return {'type': 'array', 'items': items}

    def fields(properties, required):
        return {'type': 'object', 'properties': properties, 'required': required,
                'additionalProperties': False}

    mapping = {'source': text, 'to': text, 'member': text}
    properties = {
        'schema': {'enum': [1, 2]}, 'project': text,
        'version': {'type': 'string', 'pattern': '^v[1-9][0-9]*$'},
        'date': {'type': 'string', 'pattern': r'^(日期待核对|[0-9]{4}-[0-9]{2}-[0-9]{2})$'},
        'summary': text, 'sources': array(text), 'private_sources': array(text),
        'html_replaces': array(fields({'source': text, 'entry': text, 'verification': text},
                                      ['source', 'entry', 'verification'])),
        'files': array(fields({**mapping, 'kind': {'enum': sorted(KINDS)}}, ['source', 'to', 'kind'])),
        'resources': array(fields(mapping, ['source', 'to'])), 'discard': array(text),
        'packages': array(fields({'to': text, 'files': array(text)}, ['to', 'files'])),
        '_inventory': {'type': 'object'}, 'no_prompt_reason': {'type': 'string'},
        'approval': fields({'source': text, 'quote': text,
                            'sha256': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}},
                           ['source', 'quote', 'sha256'])
    }
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            **fields(properties, ['schema', 'project', 'date', 'summary', 'sources', 'files'])}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def relative(value):
    require(isinstance(value, str) and value and '\\' not in value
            and not any(ord(c) < 32 for c in value), 'Use nonempty relative POSIX paths')
    p = PurePosixPath(value)
    require(not p.is_absolute() and all(x not in {'', '.', '..'} for x in value.split('/')),
            f'Unsafe relative path: {value}')
    return p


def local(root, value):
    p = relative(value)
    target = root
    for part in p.parts:
        target /= part
        require(not target.is_symlink(), f'Symlink is not allowed: {target}')
    require(target.resolve().is_relative_to(root), 'Path escapes the project root')
    return target


def fingerprint(stream):
    h, size = hashlib.sha256(), 0
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        size += len(block)
        h.update(block)
    return {'size': size, 'sha256': h.hexdigest()}


def file_info(path):
    require(path.is_file() and not path.is_symlink(), f'Missing regular file: {path}')
    with path.open('rb') as stream:
        return fingerprint(stream)


def inventory(root, sources, *, missing=False, record_links=False):
    def fail(error):
        raise error

    result = {}
    for name in sources:
        folder = local(root, name)
        if missing and not folder.exists():
            continue
        require(folder.is_dir(), f'Missing source directory: {name}')
        for parent, dirs, files in os.walk(folder, followlinks=False, onerror=fail):
            parent = Path(parent)
            result[parent.relative_to(root).as_posix()] = {'kind': 'directory'}
            for child in dirs + files:
                p = parent / child
                key = p.relative_to(root).as_posix()
                if p.is_symlink():
                    require(record_links, f'Relocate symlink inputs before archiving: {p}')
                    result[key] = {'kind': 'link', 'target': os.readlink(p)}
                elif not p.is_dir():
                    result[key] = {'kind': 'file', **file_info(p)}
    return result


def project_entries(root, project):
    """Inspect only the two project names. Never resolve a compatibility link."""
    require(len(relative(project).parts) == 1, 'project must be one directory name')
    entries = {}
    for prefix in ('work', 'outputs'):
        path = local(root, prefix) / project
        name = f'{prefix}/{project}'
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        entry = {'device': info.st_dev, 'inode': info.st_ino}
        if stat.S_ISLNK(info.st_mode):
            entry.update(target=os.readlink(path), changed=info.st_ctime_ns)
        else:
            require(stat.S_ISDIR(info.st_mode), f'Expected a project directory: {name}')
        entries[name] = entry
    return entries


def private_root(root, spec):
    return local(root, f"private/archives/{spec['date']}/{spec['project']}")


def check_private_links(base, retained, snapshot):
    for name, item in snapshot.items():
        if item['kind'] == 'link':
            path = base / name
            require(not os.path.isabs(item['target']) and
                    any(path.resolve(strict=True).is_relative_to(base / folder) for folder in retained),
                    f'Link would leave the private archive: {name}. Stage both original trees together.')


def cleanup_plan(root, spec):
    entries = project_entries(root, spec['project'])
    retained = spec.get('private_sources', [])
    folders = {name for name, entry in entries.items() if 'target' not in entry}
    require(folders - set(spec['sources']) == set(retained),
            'Include both project directories in sources or private_sources; run archive init again')
    for name in retained:
        dest = local(private_root(root, spec), name)
        require(not dest.exists(), f'Private archive already exists: {dest}')
        entries[name]['snapshot'] = inventory(root, [name], record_links=True)
        check_private_links(root, retained, entries[name]['snapshot'])
    return entries


def versioned_spec(spec):
    """Keep the selected delivery number. Resolve relative destinations once, before sealing the plan."""
    if not isinstance(spec, dict) or 'version' not in spec:
        return spec
    version = spec['version']
    require(isinstance(version, str) and re.fullmatch(r'v[1-9][0-9]*', version),
            'Use the actual delivery version, e.g. v7')

    def target(name):
        path = relative(name)
        first = path.parts[0]
        if re.fullmatch(r'[vV][0-9]+', first):
            require(first == version and len(path.parts) > 1, f'Conflicting archive version: {name}')
            return name
        return f'{version}/{name}'

    files = []
    for row in spec['files']:
        if row.get('kind') == 'prompt':
            files.append(row)
            continue
        if row.get('kind') in {'video', 'preview'}:
            source = relative(row.get('member', row['source']))
            if source.name == 'index.html' or row['kind'] == 'video':
                parent = source.parent.name
                require(not re.fullmatch(r'[vV][0-9]+', parent) or parent.lower() == version,
                        f'Selected source does not match {version}: {source}')
        files.append({**row, 'to': target(row['to'])})
    result = {**spec, 'files': files}
    if 'html_replaces' in spec:
        result['html_replaces'] = [{**r, 'entry': target(r['entry'])} for r in spec['html_replaces']]
    if 'packages' in spec:
        mapping = {before['to']: after['to'] for before, after in zip(spec['files'], files)}
        result['packages'] = [{**p, 'to': target(p['to']), 'files': [mapping.get(f, f) for f in p['files']]}
                              for p in spec['packages']]
    return result


def validate_spec(root, spec):
    require(isinstance(spec, dict) and spec.get('schema') in (1, 2), 'Expected archive schema 1 or 2')
    unknown = set(spec) - manifest_schema()['properties'].keys()
    require(not unknown, f'Unknown archive fields: {sorted(unknown)}')
    require(len(relative(spec['project']).parts) == 1, 'project must be one directory name')
    if 'version' in spec:
        require(spec == versioned_spec(spec), 'Delivery paths must match the selected version')
    day = spec['date']
    if day != '日期待核对':
        require(isinstance(day, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', day), 'Use YYYY-MM-DD or 日期待核对')
        date.fromisoformat(day)
    require(isinstance(spec.get('summary'), str) and spec['summary'].strip(), 'Record the actual delivery/publication status in summary')
    sources = spec['sources']
    require(isinstance(sources, list) and sources and len(sources) == len(set(sources)), 'List distinct project source directories')
    for source in sources:
        p = relative(source)
        require(len(p.parts) == 2 and p.parts[0] in {'work', 'outputs'},
                'Cleanup sources must be work/<project> or outputs/<project>, never their parent or private/')
        local(root, source)
    retained = spec.get('private_sources', [])
    require(isinstance(retained, list) and len(retained) == len(set(retained))
            and set(retained) <= {f"{parent}/{spec['project']}" for parent in ('work', 'outputs')} - set(sources),
            'Private sources must be distinct, unselected directories of this project')
    require(isinstance(spec.get('files'), list) and spec['files'], 'Select at least one deliverable')
    for name in ['resources', 'discard', 'packages', 'html_replaces']:
        require(isinstance(spec.get(name, []), list), f'{name} must be an array')
    for index, pattern in enumerate(spec.get('discard', [])):
        require(isinstance(pattern, str),
                f'discard[{index}] must be a relative path or glob string, e.g. "work/demo/check.log"')
        relative(pattern)
        require(any(pattern.startswith(source + '/') for source in sources), 'Discard patterns must stay within a selected source')
    destinations, previews = [], []
    for row in spec['files'] + spec.get('resources', []):
        require(isinstance(row, dict) and not (set(row) - {'source', 'member', 'to', 'kind'}), 'Unknown file mapping field; see archive schema for source, to, kind and ZIP member')
        require(any(row['source'].startswith(s + '/') for s in sources), 'File sources must be inside the inventoried projects')
        local(root, row['source'])
        target = relative(row['to'])
        if row in spec['files']:
            require(row.get('kind') in KINDS and target.suffix.lower() in KINDS[row['kind']], 'Deliverable kind/extension mismatch; do not retain raw ZIPs or process files')
            source_suffix = relative(row.get('member', row['source'])).suffix.lower()
            require(source_suffix in KINDS[row['kind']], 'Select a deliverable source or a specific ZIP member; do not rename process files into artifacts')
            if row['kind'] == 'preview':
                require(source_suffix == target.suffix.lower(), f'Keep the preview file extension: {target}')
                previews.append(target)
            require(target.as_posix() not in RESERVED, 'README.md and SHA256SUMS.txt are generated')
            destinations.append(target.as_posix())
        else:
            require(target.parts[:2] in {('private', 'voice'), ('private', 'models'), ('.cache', 'fonts')}
                    and len(target.parts) > 2, 'Reusable resources go to private/voice, private/models, or .cache/fonts')
            local(root, row['to'])
    entry_dirs = {path.parent for path in previews if path.name == 'index.html'}
    for path in previews:
        require(any(parent in entry_dirs for parent in path.parents),
                f'Preview needs a preview index.html in its directory or an ancestor: {path}')
    file_destinations = set(destinations)
    resources = [row['to'] for row in spec.get('resources', [])]
    # Repeated resource targets are checked by content while building the plan.
    packages = spec.get('packages', [])
    for package in packages:
        require(set(package) == {'to', 'files'}, 'Package needs to and explicit files')
        p = relative(package['to'])
        require(p.suffix == '.zip' and package['files'] and isinstance(package['files'], list), 'Package must be a ZIP of selected deliverables')
        require(all(n in file_destinations for n in package['files']), 'Package refers to an unselected deliverable')
        destinations.append(p.as_posix())
    require(len(destinations) == len(set(destinations)), 'Archive destination collision')
    all_destinations = destinations + list(RESERVED)
    if 'version' in spec:
        version = spec['version']
        require(any(d.startswith(version + '/') for d in file_destinations), 'No versioned deliverables')
        checksum = f'{version}/SHA256SUMS.txt'
        require(checksum not in destinations, 'The version checksum is generated')
        all_destinations.append(checksum)
    require(not any(a != b and b.startswith(a + '/') for a in all_destinations for b in all_destinations), 'Archive file/directory collision')
    return local(root, f"archive/{day}/{spec['project']}")


@contextmanager
def source_stream(root, row):
    path = local(root, row['source'])
    if 'member' not in row:
        with path.open('rb') as stream:
            yield stream
        return
    member = relative(row['member']).as_posix()
    with zipfile.ZipFile(path) as archive:
        matches = [i for i in archive.infolist() if i.filename == member]
        require(len(matches) == 1 and not matches[0].is_dir(), 'ZIP member must be a unique file')
        require(not stat.S_ISLNK(matches[0].external_attr >> 16), 'ZIP symlinks are not allowed')
        with archive.open(matches[0]) as stream:
            yield stream


def protected_resource(name):
    p = PurePosixPath(name)
    return p.suffix.lower() in RESOURCES or (
        p.suffix.lower() in KINDS['audio'] and re.search(r'reference|参考', p.name, re.I))


def prompt_records(root, snapshot):
    """Find registered stores across all versions selected for this episode."""
    rows, digests = [], set()
    for name in snapshot:
        path = Path(name)
        if path.parent.name != prompt_store.FOLDER:
            continue
        if re.fullmatch(r'[0-9a-f]{64}\.txt', path.name):
            require(str(path.with_name(prompt_store.INDEX)) in snapshot,
                    f'缺少提示词调用记录：{path.parent}')
        if path.name != prompt_store.INDEX:
            continue
        folder = path.parent
        recorded = prompt_store.check_store(root / folder)
        digests.update(recorded)
        target = Path('提示词') / folder.parent
        for filename in [path.name, *(value + '.txt' for value in sorted(recorded))]:
            rows.append({'source': str(folder / filename), 'to': str(target / filename), 'kind': 'prompt'})
    return rows, digests


def check_generation_inputs(root, snapshot, digests):
    # Use recorded hashes from delivered media as an independent check on the log.
    for name, info in snapshot.items():
        if info['kind'] != 'file' or not name.endswith('.json'):
            continue
        path = Path(name)
        if path.parent.name == prompt_store.FOLDER:
            continue
        raw = (root / path).read_bytes()
        voice_report = path.name.endswith('.generation.json')
        if not voice_report and not any(key in raw for key in (b'"artifacts"', b'"text_sha256"')):
            continue
        try:
            doc = json.loads(raw)
        except (ValueError, UnicodeError):
            if voice_report:
                raise ValueError(f'无法读取配音生成记录：{name}') from None
            continue
        if not isinstance(doc, dict):
            continue
        evidence = []
        if voice_report and doc.get('backend') == 'local':
            segments = doc.get('segments')
            require(isinstance(segments, list) and segments, f'缺少配音分段凭据：{name}')
            for segment in segments:
                evidence.append(segment.get('text_sha256') if isinstance(segment, dict) else None)
        if 'fingerprint' in doc and 'segment' in doc and 'text_sha256' in doc:
            evidence.append(doc['text_sha256'])
        if doc.get('schema_version') == 1 and isinstance(doc.get('artifacts'), dict):
            for item in doc['artifacts'].values():
                if not isinstance(item, dict):
                    continue
                generation = item.get('generation') or {}
                require(isinstance(generation, dict), f'无效的生成凭据：{name}')
                if generation.get('prompt') or (generation.get('method') == 'imagegen' and item.get('sha256')):
                    prompt = generation.get('prompt')
                    evidence.append(prompt.get('sha256') if isinstance(prompt, dict) else None)
        for digest in evidence:
            require(isinstance(digest, str) and digest in digests, f'生成凭据中的提示词未登记：{name} ({digest})')


def check_archive_prompts(root, spec, snapshot):
    rows, digests = prompt_records(root, snapshot)
    selected = {r['source'] for r in spec['files'] if 'member' not in r and
                r.get('kind') == 'prompt' and r['to'].startswith('提示词/')}
    for row in rows:
        require(row['source'] in selected, f"归档清单漏选提示词：{row['source']}")
    if spec['schema'] == 2:
        reason = spec.get('no_prompt_reason', '')
        require(isinstance(reason, str), 'no_prompt_reason must be text')
        if reason.strip():
            require(not digests and not selected, '已有提示词，不能声明本期未使用提示词')
        else:
            require(digests, '本期没有提示词调用记录；请核对实际输入。确实未用提示词时填写 no_prompt_reason')
        check_generation_inputs(root, snapshot, digests)


class MovieLinks(HTMLParser):
    """Check static links as well as the recorded playback test for scripted players."""
    def __init__(self, page, selected, preview_roots):
        super().__init__()
        self.parent = PurePosixPath(page).parent
        self.root = next((p for p in PurePosixPath(page).parents if p in preview_roots), PurePosixPath('.'))
        self.has_base = False
        self.movies = []
        self.selected = selected

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if tag == 'base' and key == 'href':
                if not self.has_base:
                    self.has_base = True
                    url = urlsplit((value or '').strip())
                    path = unquote(url.path)
                    # A trailing slash or dot segment denotes a directory.
                    # Otherwise the last URL component replaces the page name.
                    folder = path if path.split('/')[-1] in ('', '.', '..') else posixpath.dirname(path)
                    base = PurePosixPath(posixpath.normpath(self.parent / folder))
                    require(not url.scheme and not url.netloc and not path.startswith('/') and
                            '\\' not in path and '..' not in base.parts and base.is_relative_to(self.root),
                            f'Unsafe HTML base href: {value}')
                    self.parent = base
                continue
            if key not in ('href', 'src') or not value:
                continue
            url = urlsplit(value.strip())
            path = unquote(url.path)
            if path.lower().endswith('.mp4') and url.scheme in ('', 'file'):
                self.movies.append((url, path))

    def close(self):
        super().close()
        for url, path in self.movies:
            require(not url.scheme and not url.netloc and
                    posixpath.normpath(self.parent / path) in self.selected,
                    f'HTML still references an unselected MP4: {path}')


def verified_replacements(root, spec, snapshot, files):
    """Only an explicit offline check can classify an independent movie as redundant."""
    entries = {row['to'] for row in files if row['kind'] == 'preview'
               and PurePosixPath(row['to']).name == 'index.html'}
    kept = {row['sha256'] for row in files}
    omitted = {}
    for row in spec.get('html_replaces', []):
        require(isinstance(row, dict) and set(row) == {'source', 'entry', 'verification'}
                and isinstance(row['verification'], str) and row['verification'].strip(),
                'Record the same-version offline verification in html_replaces')
        source = row['source']
        require(row['entry'] in entries, 'Select the verified HTML entry as preview')
        require(relative(source).suffix.lower() == '.mp4' and source not in omitted
                and snapshot.get(source, {}).get('kind') == 'file', 'Expected a distinct inventoried MP4')
        require(source != spec.get('approval', {}).get('source'), 'Keep the approved video')
        require(snapshot[source]['sha256'] not in kept, 'HTML replacement conflicts with a selected video or dependency')
        omitted[source] = snapshot[source]['sha256']
    if omitted:
        selected = {row['to'] for row in files}
        roots = {PurePosixPath(entry).parent for entry in entries}
        for row in files:
            if row['to'].lower().endswith('.html'):
                parser = MovieLinks(row['to'], selected, roots)
                with source_stream(root, row) as stream:
                    parser.feed(stream.read().decode('utf-8-sig'))
                parser.close()
    return omitted


def make_plan(root, spec, *, allow_existing=False, plan_schema=PLAN_SCHEMA):
    root = Path(root).resolve()
    spec = versioned_spec(spec)
    destination = validate_spec(root, spec)
    require(allow_existing or not destination.exists(), f'Archive already exists; never overwrite: {destination}')
    snapshot = inventory(root, spec['sources'])
    check_archive_prompts(root, spec, snapshot)
    files, resources, aliases, hashes = [], [], {}, {}
    resource_targets = {}
    # Keep prompt originals under 提示词/ even if an identical script was selected first.
    selections = spec['files']
    if spec['schema'] == 2:
        selections = sorted(selections, key=lambda row: row['kind'] != 'prompt')
    for row in selections + spec.get('resources', []):
        require(row['source'] in snapshot and snapshot[row['source']]['kind'] == 'file', 'Selected source is not inventoried')
        with source_stream(root, row) as stream:
            entry = {**row, **fingerprint(stream)}
        if row in spec.get('resources', []):
            target = local(root, row['to'])
            require(not target.exists() or file_info(target) == {k: entry[k] for k in ['size', 'sha256']}, 'Reusable resource target differs; choose another name')
            identity = (entry['size'], entry['sha256'])
            if row['to'] in resource_targets:
                require(resource_targets[row['to']] == identity, 'Reusable resource destination collision: contents differ')
                continue
            resource_targets[row['to']] = identity
            resources.append(entry)
        elif entry['kind'] == 'preview':
            # The player resolves literal relative URLs, even when two files have identical bytes.
            files.append(entry)
        elif entry['sha256'] in hashes:
            aliases[entry['to']] = hashes[entry['sha256']]
        else:
            hashes[entry['sha256']] = entry['to']
            files.append(entry)
    used = {row['source'] for row in spec['files'] + spec.get('resources', [])}
    if plan_schema >= 5:
        cleanup = cleanup_plan(root, spec)
        originals = {k: v for entry in cleanup.values() for k, v in entry.get('snapshot', {}).items()}
        omitted = verified_replacements(root, spec, snapshot | originals, files)
        used.update(omitted)
    else:
        require(not spec.get('private_sources') and not spec.get('html_replaces'), 'Create a new archive plan')
    discarded, unknown = [], []
    for name, info in snapshot.items():
        if info['kind'] != 'file' or name in used:
            continue
        if protected_resource(name):
            unknown.append(name + ' (reusable resource: preserve explicitly)')
        elif Path(name).suffix.lower() in KINDS['prompt'] and (re.search(r'prompt|提示词', Path(name).name, re.I)
                or any(p.lower() in {'提示词', 'prompts'} for p in Path(name).parts[:-1])):
            unknown.append(name + ' (prompt: preserve explicitly)')
        elif any(fnmatch.fnmatchcase(name, pattern) for pattern in spec.get('discard', [])):
            discarded.append(name)
        else:
            unknown.append(name)
    require(not unknown, f'Unclassified files; keep, preserve or explicitly discard: {unknown[:20]}')
    clean_spec = {k: v for k, v in spec.items() if k != '_inventory'}
    if 'approval' in spec:
        approval = spec['approval']
        require(isinstance(approval, dict) and set(approval) == {'source', 'quote', 'sha256'}
                and isinstance(approval['quote'], str) and approval['quote'].strip(),
                'approval needs the exact quote, source video and its confirmed SHA-256')
        require(any(row['kind'] == 'video' and 'member' not in row and row['source'] == approval['source']
                    for row in spec['files']), 'Select the approved video in files')
        require(snapshot[approval['source']]['sha256'] == approval['sha256'],
                'Approved video hash differs from the file being archived')
    result = {'schema': plan_schema, 'root': str(root), 'spec': clean_spec, 'snapshot': snapshot,
              'files': files, 'resources': resources, 'aliases': aliases, 'discarded': discarded}
    if plan_schema >= 5:
        result.update(cleanup=cleanup, omitted_mp4=omitted)
    result['plan_id'] = plan_id(result)
    return result


def plan_id(plan):
    value = {k: v for k, v in plan.items() if k != 'plan_id'}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save_json(path, data, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write((json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode())
    try:
        if exclusive:
            os.link(temp, path)
        else:
            os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def copy_verified(root, row, target):
    expected = {k: row[k] for k in ['size', 'sha256']}
    if target.exists():
        require(file_info(target) == expected, f'Existing target differs: {target}')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = local(root, '.cache/archive/staging')
    staging.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=staging, delete=False) as out:
        temp = Path(out.name)
        try:
            with source_stream(root, row) as src:
                shutil.copyfileobj(src, out)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        require(file_info(temp) == expected, 'Source changed while copying; cleanup is blocked')
        os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def write_new(path, text, staging):
    data = text.encode()
    if path.exists():
        require(not path.is_symlink() and path.read_bytes() == data, f'Existing generated document differs: {path}')
    else:
        with tempfile.NamedTemporaryFile(dir=staging, delete=False) as out:
            temp = Path(out.name)
            out.write(data)
        try:
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def build_package(folder, package, aliases, staging, plan_schema=PLAN_SCHEMA):
    names = list(dict.fromkeys(aliases.get(n, n) for n in package['files']))
    readme = ('# 交付文件\n\n' + ''.join(f'- `{name}`\n' for name in names)).encode('utf-8')
    target = local(folder, package['to'])
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = target.exists()
    if not existing:
        with tempfile.NamedTemporaryFile(dir=staging, delete=False) as out:
            temp = Path(out.name)
        try:
            with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name in names:
                    archive.write(local(folder, name), name)
                archive.writestr('README.md', readme)
            os.link(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    with zipfile.ZipFile(target) as archive:
        require(set(archive.namelist()) == set(names + ['README.md'])
                and len(archive.namelist()) == len(names) + 1, 'ZIP contains unexpected or repeated members')
        # Only an interrupted older plan may already have packaged the local index.
        with archive.open('README.md') as stream:
            actual = fingerprint(stream)
        require(actual == {'size': len(readme), 'sha256': hashlib.sha256(readme).hexdigest()}
                or (existing and plan_schema < 3 and actual == file_info(folder/'README.md')),
                'ZIP verification failed: README.md')
        for name in names:
            with archive.open(name) as stream:
                require(fingerprint(stream) == file_info(local(folder, name)), f'ZIP verification failed: {name}')


def verify_folder(folder):
    require(folder.is_dir() and not folder.is_symlink(), 'Missing archive directory')
    manifest = folder/'SHA256SUMS.txt'
    require(manifest.is_file() and not manifest.is_symlink(), 'Missing archive checksums')
    expected = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split('  ', 1)
        require(re.fullmatch(r'[a-f0-9]{64}', digest) and name not in expected and name != manifest.name, 'Invalid checksum entry')
        target = local(folder, name)
        info = file_info(target)
        require(info['sha256'] == digest, f'Archive hash mismatch: {name}')
        expected[name] = info
    require(expected, 'Empty archive manifest')
    actual = set()
    for p in folder.rglob('*'):
        require(not p.is_symlink(), f'Archive contains a symlink: {p}')
        if p.is_file() and p != manifest:
            actual.add(p.relative_to(folder).as_posix())
    require(actual == set(expected), 'Archive has unlisted files')
    return expected


def verify_sources(root, plan, *, partial=False):
    actual = inventory(root, plan['spec']['sources'], missing=partial)
    expected = plan['snapshot']
    if partial:
        require(all(expected.get(name) == value for name, value in actual.items()), 'Source files changed or new files appeared; cleanup stopped')
    else:
        require(actual == expected, 'Sources changed after planning; create a fresh plan')
    return actual


def cleanup_identity(path):
    """Unlike a content hash, identify the particular file cleared by this run."""
    info = path.lstat()
    # Removing a child changes its parent's mtime. Removing a hard link also
    # changes the inode's ctime for every other name of the same file.
    modified = info.st_mtime_ns if stat.S_ISREG(info.st_mode) else None
    return [info.st_dev, info.st_ino, getattr(info, 'st_birthtime_ns', None), modified]


def check_cleanup_identity(path, name, receipt, receipt_path):
    if 'source_ids' in receipt:
        unchanged = receipt['source_ids'].get(name) == cleanup_identity(path)
    else:
        # Older verified receipts predate source IDs. Never delete a file
        # created or changed after that receipt, even if its bytes match.
        unchanged = path.is_dir() or path.lstat().st_ctime_ns < receipt_path.stat().st_mtime_ns
    require(unchanged, f'Source replaced since verification; cleanup stopped: {name}')


def check_project_entries(root, plan, *, resume=False):
    """Check both original names even when the deliverables came from staging."""
    spec = plan['spec']
    current = project_entries(root, spec['project'])
    expected = plan['cleanup']
    require(current.keys() <= expected.keys(), 'New project entry appeared; cleanup stopped')
    for name, entry in expected.items():
        identity = {k: v for k, v in entry.items() if k != 'snapshot'}
        present = name in current
        require((resume and not present) or current.get(name) == identity,
                f'Project directory or link changed: {name}')
        if not resume or name not in spec.get('private_sources', []):
            continue
        vault = private_root(root, spec)
        dest = local(vault, name)
        require(dest.exists() != present, f'Private archive missing or conflicting: {dest}')
        if present:
            require(inventory(root, [name], record_links=True) == entry['snapshot'],
                    f'Private source changed: {name}')


def verify_originals(root, plan):
    spec = plan['spec']
    for name in spec.get('private_sources', []):
        vault = private_root(root, spec)
        entry = plan['cleanup'][name]
        dest = local(vault, name)
        require(dest.is_dir(), f'Missing private archive: {dest}')
        info = dest.stat()
        require((info.st_dev, info.st_ino) == (entry['device'], entry['inode'])
                and inventory(vault, [name], record_links=True) == entry['snapshot'],
                f'Private archive verification failed: {dest}')
        check_private_links(vault, spec['private_sources'], entry['snapshot'])


def retain_originals(root, plan):
    """Move inventoried originals as a unit, without following links or merging trees."""
    spec = plan['spec']
    for name in spec.get('private_sources', []):
        source = local(root, name)
        if not source.exists():  # A verified rename completed on a previous attempt.
            continue
        vault = private_root(root, spec)
        dest = local(vault, name)
        vault.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.parent.mkdir(exist_ok=True)
        require(not os.path.lexists(dest), f'Private archive already exists: {dest}')
        source.rename(dest)
    verify_originals(root, plan)


def finish_cleanup(root, plan):
    spec = plan['spec']
    if plan['schema'] >= 5:
        for name, entry in plan['cleanup'].items():
            if 'target' not in entry:
                continue
            current = project_entries(root, spec['project']).get(name)
            if current is None:
                continue
            require(current == entry, f'Project link changed during cleanup: {name}')
            # Only the entry itself, even if dangling. Never resolve or remove its target.
            (root / name).unlink()
        require(not project_entries(root, spec['project']), 'Project cleanup incomplete')
    for name in spec['sources']:
        require(not os.path.lexists(local(root, name)), f'Source still exists: {name}')


def validate_plan(root, plan):
    require(plan.get('schema') in (1, 2, 3, 4, PLAN_SCHEMA) and plan.get('root') == str(root), 'Plan belongs to a different project root')
    require(plan.get('plan_id') == plan_id(plan), 'Plan changed; edit the manifest and create a new plan')
    destination = validate_spec(root, plan['spec'])
    require(plan['schema'] >= 5 or not plan['spec'].get('private_sources'), 'Private sources require a new plan')
    sources = plan['spec']['sources']
    for name, info in plan['snapshot'].items():
        require(any(name == s or name.startswith(s + '/') for s in sources), 'Snapshot escapes cleanup scope')
        local(root, name)
        require(info.get('kind') in {'file', 'directory'}, 'Invalid snapshot kind')
    for row in plan['files'] + plan['resources']:
        original = {k: v for k, v in row.items() if k not in {'size', 'sha256'}}
        require(original in plan['spec']['files'] + plan['spec'].get('resources', []), 'Plan mapping differs from its specification')
        require(isinstance(row.get('size'), int) and row['size'] >= 0
                and re.fullmatch(r'[a-f0-9]{64}', row.get('sha256', '')), 'Invalid planned fingerprint')
    return destination


def run_plan(root, plan):
    """Replay safely; after a completed run, never touch a newly recreated work folder."""
    root = Path(root).resolve()
    target = validate_plan(root, plan)
    cache = local(root, '.cache/archive')
    cache.mkdir(parents=True, exist_ok=True)
    import fcntl
    lock = local(root, '.cache/archive/lock')
    with lock.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another archive operation is running') from None
        staging = local(root, '.cache/archive/staging')
        staging.mkdir(exist_ok=True)
        # Only this locked tool owns the staging directory. A killed copy never
        # leaves a partial deliverable in archive/; remove its cache on retry.
        for temp in staging.iterdir():
            require(temp.is_file() and not temp.is_symlink(), 'Unexpected archive staging entry')
            temp.unlink()
        receipt_path = local(root, f'.cache/archive/{plan_id(plan)}.receipt.json')
        receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else None
        if receipt:
            require(receipt.get('plan_id') == plan_id(plan), 'Receipt belongs to another plan')
        if receipt and receipt['phase'] in {'verified', 'complete'}:
            require(verify_folder(target) == receipt['artifacts'], 'Archive differs from the verified receipt')
            for row in plan['resources']:
                require(file_info(local(root, row['to'])) == {k: row[k] for k in ['size','sha256']}, 'Preserved resource differs')
            if receipt['phase'] == 'complete':
                verify_originals(root, plan)
                return {'status': 'already_complete', 'archive': str(target)}
        else:
            verify_sources(root, plan)
            if plan['schema'] >= 5:
                check_project_entries(root, plan)
            require(make_plan(root, plan['spec'], allow_existing=True, plan_schema=plan['schema']) == plan, 'Plan does not match its source selection; create a fresh plan')
            if receipt is None:
                require(not target.exists(), 'Destination already exists; no overwrite or merge')
                target.mkdir(parents=True, exist_ok=False)
                receipt = {'plan_id': plan_id(plan), 'phase': 'copying'}
                save_json(receipt_path, receipt, exclusive=True)
            require(target.is_dir(), 'Incomplete archive directory is missing')
            for row in plan['files']:
                copy_verified(root, row, local(target, row['to']))
            for row in plan['resources']:
                copy_verified(root, row, local(root, row['to']))
            spec = plan['spec']
            index = f"# {spec['project']}\n\n{spec['summary'].strip()}\n\n归档日期：{spec['date']}\n\n"
            if 'version' in spec:
                version = spec['version']
                entry = f'{version}/index.html'
                if any(row['to'] == entry for row in plan['files']):
                    index += f'[打开 {version.upper()}]({entry})\n\n'
            if 'approval' in spec:
                approval = spec['approval']
                selected = next(row['to'] for row in spec['files'] if row['source'] == approval['source']
                                and row['kind'] == 'video' and 'member' not in row)
                name = plan['aliases'].get(selected, selected)
                quote = approval['quote']
                # Retried plans must reproduce the original index byte for byte.
                # Fence multiline quotes without flattening whitespace or interpreting headings.
                if plan['schema'] >= 4 and quote != ' '.join(quote.split()):
                    fence = '`' * max(3, 1 + max(map(len, re.findall(r'`+', quote)), default=0))
                    quote = f'\n\n{fence}\n{quote}\n{fence}\n'
                index += f"用户原话：{quote}\n对应成片：`{name}` · SHA-256 `{approval['sha256']}`\n\n"
            if spec.get('no_prompt_reason'):
                index += f"本期未使用提示词：{spec['no_prompt_reason']}\n\n"
            for item in spec.get('html_replaces', []):
                index += (f"同版 HTML `{item['entry']}` 已离线核验。{item['verification']}\n"
                          f"省去独立整片 `{Path(item['source']).name}` · SHA-256 `{plan['omitted_mp4'][item['source']]}`\n\n")
            for row in plan['files']:
                index += f"- `{row['to']}`"
                if plan['schema'] >= 2 and row['kind'] == 'video':
                    index += f" · SHA-256 `{row['sha256']}`"
                index += '\n'
            if plan['aliases']:
                index += '\n相同内容仅保留一份：\n' + '\n'.join(f'- `{a}` → `{b}`' for a,b in plan['aliases'].items()) + '\n'
            write_new(target/'README.md', index, staging)
            for package in spec.get('packages', []):
                build_package(target, package, plan['aliases'], staging, plan['schema'])
            # Bind the archive to planned bytes, not to whatever is on disk after copying.
            expected = {r['to']: {k: r[k] for k in ('size', 'sha256')} for r in plan['files']}
            for name in ['README.md'] + [p['to'] for p in spec.get('packages', [])]:
                expected[name] = file_info(local(target, name))
            if 'version' in spec:
                prefix = spec['version'] + '/'
                checksum = prefix + 'SHA256SUMS.txt'
                content = ''.join(f"{expected[n]['sha256']}  {n[len(prefix):]}\n"
                                  for n in sorted(expected) if n.startswith(prefix))
                write_new(local(target, checksum), content, staging)
                expected[checksum] = file_info(local(target, checksum))
            write_new(target/'SHA256SUMS.txt', ''.join(f"{expected[n]['sha256']}  {n}\n" for n in sorted(expected)), staging)
            require(verify_folder(target) == expected, 'Archive verification failed')
            verify_sources(root, plan)
            if plan['schema'] >= 5:
                check_project_entries(root, plan)
            receipt.update(phase='verified', artifacts=expected, source_ids={
                name: cleanup_identity(local(root, name)) for name in plan['snapshot']
            })
            save_json(receipt_path, receipt)
        # Never recursively delete a directory: only remove exact, hashed inventory entries.
        require(verify_folder(target) == receipt['artifacts'], 'Archive changed before cleanup')
        for row in plan['resources']:
            require(file_info(local(root, row['to'])) == {k: row[k] for k in ['size','sha256']}, 'Preserved resource changed before cleanup')
        remaining = verify_sources(root, plan, partial=True)
        for name in remaining:
            check_cleanup_identity(local(root, name), name, receipt, receipt_path)
        if plan['schema'] >= 5:
            check_project_entries(root, plan, resume=True)
            retain_originals(root, plan)
        for name, info in plan['snapshot'].items():
            if info['kind'] != 'file':
                continue
            path = local(root, name)
            if path.exists():
                require(file_info(path) == {k: info[k] for k in ['size','sha256']}, 'Source changed during cleanup')
                check_cleanup_identity(path, name, receipt, receipt_path)
                path.unlink()
        dirs = [n for n,i in plan['snapshot'].items() if i['kind'] == 'directory']
        for name in sorted(dirs, key=lambda n: len(PurePosixPath(n).parts), reverse=True):
            path = local(root, name)
            if path.exists():
                check_cleanup_identity(path, name, receipt, receipt_path)
                path.rmdir()  # New/unplanned files keep their directory and abort cleanup.
        finish_cleanup(root, plan)
        receipt['phase'] = 'complete'
        receipt.pop('source_ids', None)
        save_json(receipt_path, receipt)
        return {'status': 'complete', 'archive': str(target), 'files': len(plan['files']),
                'deduplicated': len(plan['aliases']), 'resources': len(plan['resources'])}


def main(argv=None, *, prog=None):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__)
    ap.add_argument('--root', type=Path, default=Path.cwd(), help='Production project root; defaults to cwd')
    sub = ap.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init', help='Create a draft manifest with a read-only inventory')
    init.add_argument('project'); init.add_argument('--source', action='append',
        help='Select a source tree. Unselected same-project originals are inventoried for private retention.')
    dates = init.add_mutually_exclusive_group()
    dates.add_argument('--date', default=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat())
    dates.add_argument('--unknown-date', action='store_const', const='日期待核对', dest='date',
                       help='Historical episode whose date cannot be verified')
    init.add_argument('--output', required=True)
    init.add_argument('--version', type=str.lower, help='Final delivery number, e.g. v7. Keeps deliverables under v7/')
    init.add_argument('--approved-video', metavar='SOURCE', help='File that the user confirmed; pair with --approval-quote')
    init.add_argument('--approval-quote', metavar='TEXT', help='Exact words for this version of --approved-video')
    mode = init.add_mutually_exclusive_group()
    mode.add_argument('--no-prompts-reason', help='Why this episode genuinely used no prompts')
    mode.add_argument('--legacy', action='store_true', help='Inventory a project made before prompt recording')
    plan = sub.add_parser('plan', help='Validate choices and bind all source hashes; no archive mutation')
    plan.add_argument('manifest'); plan.add_argument('--output', required=True)
    run = sub.add_parser('run', help='Copy, verify, rebuild packages and clean only planned sources')
    run.add_argument('plan')
    verify = sub.add_parser('verify', help='Read-only verification of an existing archive')
    verify.add_argument('directory')
    sub.add_parser('schema', help='Print the JSON Schema for a completed archive manifest')
    args = ap.parse_args(argv); root = args.root.resolve()
    if args.command == 'schema':
        result = manifest_schema()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result
    if args.command in {'init','plan'}:
        output = local(root, args.output)
        require(relative(args.output).parts[:2] == ('.cache', 'archive'), 'Drafts/plans belong in .cache/archive/, outside cleanup directories')
        require(not output.exists(), 'Do not overwrite an existing manifest or plan')
    if args.command == 'init':
        entries = project_entries(root, args.project)
        folders = [name for name, entry in entries.items() if 'target' not in entry]
        sources = args.source or folders
        require(sources, 'No matching projects; specify --source work/<project> or outputs/<project>')
        draft = {'schema':1 if args.legacy else 2,'project':args.project,'date':args.date,'summary':'', 'sources':sources,
                 'files':[],'resources':[],'discard':[],'packages':[], 'html_replaces':[]}
        if args.version is not None:
            draft['version'] = args.version
        retained = [name for name in folders if name not in sources]
        if retained:
            draft['private_sources'] = retained
        if args.no_prompts_reason:
            draft['no_prompt_reason'] = args.no_prompts_reason
        # Validate scope before walking. Empty choices are intentional in a draft.
        validate_spec(root, versioned_spec({**draft,'summary':'draft','files':[{'source':sources[0]+'/draft.txt','to':'稿件/draft.txt','kind':'script'}]}))
        draft['_inventory'] = inventory(root, sources)
        if args.approved_video is not None or args.approval_quote is not None:
            require(args.approved_video and args.approval_quote and args.approval_quote.strip(),
                    'Provide both --approved-video and --approval-quote')
            source = draft['_inventory'].get(args.approved_video, {})
            require(source.get('kind') == 'file' and Path(args.approved_video).suffix.lower() in KINDS['video'],
                    '--approved-video must be a video in the inventoried sources')
            draft['approval'] = {'source':args.approved_video, 'quote':args.approval_quote, 'sha256':source['sha256']}
        draft['files'], _ = prompt_records(root, draft['_inventory'])
        for name, entry in draft['_inventory'].items():
            if name.endswith('.zip') and entry['kind'] == 'file':
                with zipfile.ZipFile(local(root,name)) as z:
                    entry['members'] = [i.filename for i in z.infolist() if not i.is_dir()]
        save_json(output,draft,exclusive=True)
        result = {'draft':str(output),'files_to_classify':sum(i['kind']=='file' for i in draft['_inventory'].values())}
        if retained:
            result['private_sources'] = retained
    elif args.command == 'plan':
        spec = json.loads(local(root,args.manifest).read_text())
        result_plan = make_plan(root,spec)
        save_json(output,result_plan,exclusive=True)
        result = {'plan':str(output),'archive':f"archive/{spec['date']}/{spec['project']}",
                  'keep':[r['to'] for r in result_plan['files']], 'aliases':result_plan['aliases'],
                  'preserve':[r['to'] for r in result_plan['resources']], 'discard_count':len(result_plan['discarded']),
                  'cleanup':spec['sources'],
                  'omitted_mp4':result_plan['omitted_mp4'],
                  'unlink':[n for n,e in result_plan['cleanup'].items() if 'target' in e],
                  'private_moves':{n:str(private_root(root, spec)/n) for n in spec.get('private_sources', [])}}
    elif args.command == 'run':
        result = run_plan(root,json.loads(local(root,args.plan).read_text()))
    else:
        relative_path=relative(args.directory)
        require(relative_path.parts[0]=='archive' and len(relative_path.parts)>=3,'Verify an archive project directory')
        result={'valid':True,'files':len(verify_folder(local(root,args.directory)))}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return result


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile) as error:
        raise SystemExit(str(error))
