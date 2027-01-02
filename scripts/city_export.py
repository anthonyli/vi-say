# SPDX-License-Identifier: Apache-2.0
"""Export the embedded city data through the same deterministic WebGL film pass."""
import base64
import gzip
import io
import json
import math
import mmap
import os
from pathlib import Path
import re
import subprocess
import tempfile
import wave

from audio_timing import count_frames_and_secs, ffmpeg
from city_live import PLAYER, assemble
from preview_versions import file_hash


class FrozenStore:
    """Read only the data and base64 payloads. Never run code copied from an input HTML."""

    def __init__(self, src):
        self.src = src
        tag = b'<script>window.viSayPreview='
        offset = src.find(tag)
        if offset < 0:
            raise ValueError('需要实时城市单文件 HTML。旧版预渲染项目使用 city-render')
        offset += len(tag)
        tail = src.find(b'</script>', offset)
        if tail < 0:
            raise ValueError('时间轴缺失')
        pack = json.loads(src[offset:tail])
        self.doc, self.store = pack['props'], pack['store']
        if 'live' not in self.doc or not self.doc.get('shots'):
            raise ValueError('不是实时三维时间轴')
        self.parts = []
        cursor = tail + len(b'</script>')
        for i in range(len(self.store['blocks'])):
            start = f'<script type="application/octet-stream" id="part-{i}">'.encode()
            while src[cursor:cursor+1].isspace():
                cursor += 1
            if src[cursor:cursor+len(start)] != start:
                raise ValueError(f'资源分块缺失或顺序错误 {i}')
            pos = cursor + len(start)
            end = src.find(b'</script>', pos)
            if end <= pos or not re.compile(rb'[A-Za-z0-9+/]+={0,2}').fullmatch(src, pos, end):
                raise ValueError(f'离线资源内容异常 {i}')
            self.parts.append((cursor, pos, end))
            cursor = end + len(b'</script>')

    def directory(self):
        return self.store

    def write(self, stream):
        for start, _, end in self.parts:
            stream.write(memoryview(self.src)[start:end])
            stream.write(b'</script>\n')

    def audio(self):
        info = self.store['files']['audio']
        i = info['block']
        if type(i) is not int or not 0 <= i < len(self.parts) or info.get('join'):
            raise ValueError('声音分块异常')
        _, a, b = self.parts[i]
        compressed, size = self.store['blocks'][i]
        raw = base64.b64decode(self.src[a:b], validate=True)
        if compressed:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
                raw = f.read(size + 1)
        if len(raw) != info['size'] or size != len(raw):
            raise ValueError('声音分块不完整')
        with wave.open(io.BytesIO(raw), 'rb') as wav:
            if abs(wav.getnframes() - wav.getframerate() * self.doc['duration']) > 1:
                raise ValueError('内嵌音轨与影片时长不符')
        return raw


def interval(doc, start=0, end=None):
    fps, duration = doc['fps'], doc['duration']
    if not (type(fps) is int and 0 < fps <= 60 and math.isfinite(duration) and duration > 0):
        raise ValueError('不支持的帧率或片长')
    end = duration if end is None else end
    if not 0 <= start < end <= duration:
        raise ValueError('时间区间超出片长')
    first, last = math.ceil(start * fps), math.ceil(end * fps)
    if last - first < 2:
        raise ValueError('所选区间须至少两帧')
    return first, last


def metadata(doc, first, last):
    """Rebase chapter times for clips, keeping the chapter active at the in point."""
    def clean(text):
        return re.sub(r'([\\=;#])', r'\\\1', ' '.join(text.splitlines()))
    fps = doc['fps']
    marks = {}
    limit = round(1000 * (last - first) / fps)
    for t, title in doc['live'].get('chapters', []):
        ms = max(0, round(1000 * (t - first / fps)))
        if ms < limit:
            marks[ms] = title
    lines = [';FFMETADATA1', 'title=' + clean(doc['title'])]
    times = sorted(marks)
    for ms, end in zip(times, times[1:] + [limit]):
        lines.extend(['[CHAPTER]', 'TIMEBASE=1/1000', f'START={ms}', f'END={end}', 'title=' + clean(marks[ms])])
    return '\n'.join(lines) + '\n'


def encode(folder, first, last):
    """Use only an isolated, newly created agent space. Never close a user's browser tab."""
    space = '城市影片导出-' + folder.name
    job = dict(space=space, first=first, last=last, uri=(folder/'render.html').as_uri(),
               track=str(folder/'video.h264'))
    js = 'const job=' + json.dumps(job) + ';\n' + (PLAYER/'export-frames.mjs').read_text(encoding='utf-8')
    cli = ['ego-browser', 'nodejs']
    try:
        subprocess.run(cli, input=js, text=True, check=True)
    finally:
        cleanup = ('const name=' + json.dumps(space) + ';'
                   'const entry=(await listTaskSpaces()).find(s=>s.name===name);'
                   'if(entry && !["user","agentDelegatedToUser"].includes(entry.ownership))'
                   'await (await useTaskSpace(name)).finish({keep:[]});')
        subprocess.run(cli, input=cleanup, text=True, check=False)


def mux(folder, doc, first, last):
    fps = doc['fps']
    (folder/'chapters.txt').write_text(metadata(doc, first, last), encoding='utf-8')
    movie = folder/'movie.mp4'
    subprocess.run([
        ffmpeg(), '-nostdin', '-loglevel', 'error', '-xerror',
        '-fflags', '+genpts', '-r', str(fps), '-f', 'h264', '-i', str(folder/'video.h264'),
        '-ss', str(first/fps), '-t', str((last-first)/fps), '-i', str(folder/'audio.wav'),
        '-f', 'ffmetadata', '-i', str(folder/'chapters.txt'), '-map', '0:v:0', '-map', '1:a:0',
        '-map_metadata', '2', '-map_chapters', '2', '-c:v', 'copy', '-bsf:v', f'h264_metadata=tick_rate={fps*2}',
        '-c:a', 'aac', '-ar', '48000', '-b:a', '164k', '-movflags', '+faststart', str(movie),
    ], check=True)
    frames, seconds = count_frames_and_secs(movie)
    # FFmpeg -progress reports either the final PTS or the end of that
    # frame, rounded to microseconds. Check both, keeping the count exact.
    timing_error = min(abs(seconds - n/fps) for n in (frames - 1, frames))
    if frames != last-first or timing_error > 1e-6:
        raise ValueError(f'输出为 {frames} 帧，末帧时间 {seconds}，预期 {last-first} 帧，帧率 {fps}')
    return movie


def export(source, target, start=0, end=None):
    source = Path(source).resolve(strict=True)
    target = Path(target).absolute()
    report = target.with_suffix('.timeline.json')
    if target.suffix.lower() != '.mp4':
        raise ValueError('成片请使用 .mp4 后缀')
    for path in [target, report]:
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.city-', dir=target.parent) as tmp:
        folder = Path(tmp).resolve()
        with source.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as src:
            store = FrozenStore(src)
            doc = store.doc
            first, last = interval(doc, start, end)
            digest = file_hash(source)
            (folder/'audio.wav').write_bytes(store.audio())
            program = folder/'player.js'
            subprocess.run(['node', str(PLAYER/'build-live.mjs'), str(program), '--export'], check=True)
            assemble(store, doc, program, folder/'render.html')
        encode(folder, first, last)
        movie = mux(folder, doc, first, last)
        points = {first}
        for row in doc['shots'] + (doc.get('credits') or {}).get('cards', []):
            if first <= row['first'] < last:
                points.add(row['first'])
        audit = dict(source_sha256=digest, sha256=file_hash(movie), fps=doc['fps'],
                     first=first, last=last, frames=last-first,
                     shots=[{'first': f-first} for f in sorted(points)])
        log = folder/'timeline.json'
        log.write_text(json.dumps(audit, indent=2) + '\n', encoding='utf-8')
        # The temporary folder is on the target volume. Publish without clobbering a later file.
        os.link(log, report)
        try:
            os.link(movie, target)
        except OSError:
            report.unlink()
            raise
    return target
