# SPDX-License-Identifier: Apache-2.0
"""Recover the runtime GLBs from a vi-say city HTML without executing page code."""
import base64
from hashlib import sha256
import json
from mmap import ACCESS_READ, mmap
import re
import zlib

from city_live import read_traffic
from city_release import write_json
from city_roam import read_glb
from city_start import new_directory

DATA = b'<script>window.viSayPreview='
END = b'</script>'
PART = re.compile(rb'<script type="application/octet-stream" id="part-(\d+)">')
MAX_GLB = 1024 ** 3


def directory(page):
    start = page.find(DATA)
    if start < 0:
        raise ValueError('需要本期编号版的单文件城市 HTML')
    start += len(DATA)
    end = page.find(END, start)
    if end < 0 or end - start > 64 * 1024 ** 2:
        raise ValueError('城市数据目录缺失或过大')
    doc = json.loads(page[start:end])
    spans = {}
    for tag in PART.finditer(page, end):
        number = int(tag[1])
        stop = page.find(END, tag.end())
        if stop < 0 or number in spans:
            raise ValueError('模型资源块未闭合或编号重复')
        spans[number] = (tag.end(), stop)
    return doc['props'], doc['store'], spans


def block(page, blocks, spans, index, limit):
    if type(index) is not int or not 0 <= index < len(blocks) or index not in spans:
        raise ValueError('找不到模型资源块')
    compressed, size = blocks[index]
    a, b = spans[index]
    if (compressed not in (0, 1) or type(size) is not int or not 0 <= size <= limit
            or b - a > 4 * ((size + 2) // 3)):
        raise ValueError('模型资源块长度越界')
    data = base64.b64decode(page[a:b], validate=True)
    if compressed:
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            data = decoder.decompress(data, size + 1)
        except zlib.error as exc:
            raise ValueError('模型资源块解压失败') from exc
        if not decoder.eof or decoder.unused_data:
            raise ValueError('模型资源块不完整')
    if len(data) != size:
        raise ValueError('模型资源块长度不符')
    return data


def restore(page, blocks, spans, row, path):
    """Insert shared ranges at their absolute offsets in the original GLB."""
    size = row['size']
    rest = memoryview(block(page, blocks, spans, row['block'], size))
    with path.open('xb') as dest:
        for offset, index in row.get('join', []):
            if type(offset) is not int or not dest.tell() <= offset < size:
                raise ValueError('共享模型片段偏移有误')
            count = offset - dest.tell()
            if count > len(rest):
                raise ValueError('共享模型片段缺失')
            dest.write(rest[:count])
            rest = rest[count:]
            dest.write(block(page, blocks, spans, index, size - offset - len(rest)))
        dest.write(rest)
        if dest.tell() != size:
            raise ValueError('模型拼接后长度不符')
    read_glb(path)
    with path.open('rb') as src:
        digest = sha256()
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def extract(html, output):
    index = dict(files={}, models={}, views={})
    with html.open('rb') as src, mmap(src.fileno(), 0, access=ACCESS_READ) as page, new_directory(output) as dest:
        props, store, spans = directory(page)
        budget = 4 * MAX_GLB
        for name, row in store['files'].items():
            if not name.endswith('.glb'):
                continue
            if not re.fullmatch(r'[\w-]{1,64}\.glb', name):
                raise ValueError('模型文件名有误')
            size = row['size']
            if type(size) is not int or not 0 < size <= min(MAX_GLB, budget):
                raise ValueError('离线模型过大或长度无效')
            budget -= size
            digest = restore(page, store['blocks'], spans, row, dest / name)
            index['files'][name] = dict(size=size, sha256=digest)
            if name == 'street.glb':
                index['scene'] = name
                continue
            shots = [s for s in props['shots'] if s.get('model') == name and not s.get('region')]
            if shots:
                key = name[:-4]
                shot = shots[0]
                index['models'][key] = dict(label=shot.get('label', ''), glb=name, poses=shot.get('poses', []),
                                            source=shot.get('credit', ''), rights='unverified')
                index['views'][key] = [{k: s[k] for k in ('label', 'poses', 'credit', 'first', 'last') if k in s}
                                       for s in shots]
        if not index['files']:
            raise ValueError('页面中没有内嵌 GLB 模型')
        if 'scene' in index and props.get('live', {}).get('traffic'):
            index['traffic'] = 'traffic.json'
            path = dest / index['traffic']
            write_json(path, props['live']['traffic'])
            read_traffic(path)
        write_json(dest / '模型索引.json', index)
    return dict(files=len(index['files']), details=len(index['models']), output=str(output))
