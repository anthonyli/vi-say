# SPDX-License-Identifier: Apache-2.0
"""Build an offline HTML resource store. No file:// fetches or movie tracks."""
import base64
from collections import Counter
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import io
import json
import re
from pathlib import Path
import struct
import wave

from city_roam import read_glb


class _Guide(HTMLParser):
    """Reject accidental dependencies and executable content in a printed guide."""

    elements = set(('style article section header footer main span p small h1 h2 h3 h4 ol li ul img time '
                    'nav details summary b em i div strong svg path symbol use a code br figure figcaption').split())

    def handle_starttag(self, tag, attrs):
        if tag not in self.elements:
            raise ValueError('离线导览含不支持的标签 ' + tag)
        for name, value in attrs:
            value = value or ''
            if name.startswith('on') or name in {'srcset', 'ping', 'xlink:href', 'is'}:
                raise ValueError('离线导览含不支持的属性 ' + name)
            if name == 'src':
                if tag != 'img' or not re.fullmatch(r'data:image/(?:jpeg|webp|png);base64,[a-zA-Z0-9+/]+=*', value):
                    raise ValueError('导览插图须内嵌为 JPEG、WebP 或 PNG')
            if name == 'href' and not (value.startswith('#') or tag == 'a' and value.startswith('https://')):
                raise ValueError('导览只允许页内跳转与 HTTPS 资料链接')
            if name == 'style':
                self.handle_data(value)

    def handle_data(self, data):
        if re.search(r'@import\b|url\s*\(', data, re.I):
            raise ValueError('导览不能引用外部样式或资源')


def guide_fragment(path):
    data = path.read_text(encoding='utf-8')
    check = _Guide()
    check.feed(data)
    check.close()
    return data.encode()


def json_script(data):
    """Untrusted caption or credit text cannot close the script element."""
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace(
        '<', r'\u003c').replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')


def audio_track(source, seconds):
    """Pad the mix to the last credit so one audio clock can drive all shots."""
    with wave.open(str(source), 'rb') as src:
        count = round(seconds * src.getframerate())
        if src.getnframes() > count + 1:
            raise ValueError('声音超过影片时长')
        pcm = src.readframes(count)
        pad = max(0, count - src.getnframes())
        fill = b'\x80' if src.getsampwidth() == 1 else b'\0'
        stream = io.BytesIO()
        with wave.open(stream, 'wb') as out:
            out.setparams(src.getparams())
            out.writeframes(pcm + fill * pad * src.getnchannels() * src.getsampwidth())
        return stream.getvalue()


def ranges(path):
    """Find large embedded textures or geometry without touching offset tables.

    Some exporters interleave or reuse byte ranges. Overlaps remain in the
    parent stream. Splitting is strictly an optimisation, never a GLB rewrite.
    """
    model = read_glb(path)
    with path.open('rb') as f:
        f.seek(12)
        start = struct.unpack('<I', f.read(4))[0] + 28
        views = {(start + int(v.get('byteOffset', 0)), int(v['byteLength']))
                 for v in model.get('bufferViews', [])
                 if not v.get('buffer', 0) and v['byteLength'] >= 16384}
        end = start
        for offset, size in sorted(views):
            if offset < end:
                continue
            f.seek(offset)
            part = f.read(size)
            if len(part) != size:
                raise ValueError('GLB 数据越界 ' + path.name)
            end = offset + size
            yield offset, end, sha256(part).digest()


class Store:
    """Use one independently decompressible stream per unique shared range.

    Group the rest of each GLB so tiny interleaved views don't become a
    multitude of script elements. No executable code is generated from data.
    """
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.blocks = []
        self.keys = {}
        self.index = {}
        self.saved = 0

    def store(self, data, *, raw=False):
        key = sha256(data).hexdigest()
        if key in self.keys:
            self.saved += len(data)
            return self.keys[key]
        encoded = data if raw else gzip.compress(data, compresslevel=5, mtime=0)
        compressed = len(encoded) < len(data) * .97
        if not compressed:
            encoded = data
        index = len(self.blocks)
        block = self.folder / f'{index}.b64'
        block.write_bytes(base64.b64encode(encoded))
        self.blocks.append((block, compressed, len(data)))
        self.keys[key] = index
        return index

    def add(self, key, data, *, raw=False):
        self.index[key] = dict(size=len(data), block=self.store(data, raw=raw))

    def models(self, sources):
        offsets = {k: list(ranges(p)) for k, p in sources.items()}
        counts = Counter(h for pieces in offsets.values() for _, _, h in pieces)
        for name, path in sources.items():
            data = path.read_bytes()
            src = memoryview(data)
            residue = bytearray()
            end, join = 0, []
            for a, b, digest in offsets[name]:
                if counts[digest] < 2:
                    continue
                residue.extend(src[end:a])
                join.append([a, self.store(src[a:b])])
                end = b
            if not join:
                self.add(name, data)
                continue
            residue.extend(src[end:])
            self.index[name] = dict(size=len(data), block=self.store(residue), join=join)

    def directory(self):
        return dict(files=self.index, blocks=[[int(c), n] for _, c, n in self.blocks])

    def write(self, file):
        for i, (block, _, _) in enumerate(self.blocks):
            file.write(f'<script type="application/octet-stream" id="part-{i}">'.encode())
            with block.open('rb') as src:
                while chunk := src.read(1024 * 1024):
                    file.write(chunk)
            file.write(b'</script>\n')
