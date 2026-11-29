#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Export paired city-story subtitles and index every line containing a reviewed name."""
import argparse
from bisect import bisect_right
import html
import json
import os
import wave
from pathlib import Path
from urllib.parse import quote

from render_captions import srt_text, timestamp, validate_captions


def listening_page(groups, audio, output, duration):
    src = html.escape(quote(os.path.relpath(audio.resolve(), output.resolve()), safe='/'))
    sections = []
    for term, cues in groups.items():
        rows = []
        for cue in cues:
            start = max(0, cue['start'] - .2)
            end = min(duration, cue['end'] + .2)
            label = f"{timestamp(cue['start'])}　{html.escape(cue['text'])}"
            rows.append(f'<li><button type="button" data-start="{start:.3f}" '
                        f'data-end="{end:.3f}">{label}</button></li>')
        sections.append(f'<h2>{html.escape(term)}（{len(rows)} 句）</h2><ol>{"".join(rows)}</ol>')
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>地名逐句试听</title>
<style>body{{max-width:48rem;margin:auto;padding:1.2rem;font:1rem/1.6 system-ui}}
audio{{width:100%}}button{{font:inherit;text-align:left;padding:.45rem;cursor:pointer}}</style>
<h1>地名逐句试听</h1><audio controls preload="metadata" src="{src}"></audio>
{''.join(sections)}
<script>
const audio = document.querySelector('audio');
let stopAt = null;
document.addEventListener('click', event => {{
  const button = event.target.closest('button[data-start]');
  if (!button) return;
  audio.currentTime = Number(button.dataset.start);
  stopAt = Number(button.dataset.end);
  audio.play();
}});
audio.addEventListener('timeupdate', () => {{
  if (stopAt !== null && audio.currentTime >= stopAt) audio.pause();
}});
audio.addEventListener('pause', () => {{ stopAt = null; }});
</script></html>'''


def term_windows(cues, term):
    """Return each complete playback window, including terms spanning adjacent cues."""
    boundaries = []
    parts = []
    length = 0
    for cue in cues:
        piece = cue['text'].strip()
        parts.append(piece)
        length += len(piece)
        boundaries.append(length)
    text = ''.join(parts)
    windows = {}
    offset = text.find(term)
    while offset >= 0:
        first = bisect_right(boundaries, offset)
        last = bisect_right(boundaries, offset + len(term) - 1)
        windows[first, last] = dict(start=cues[first]['start'], end=cues[last]['end'],
                                    text=''.join(parts[first:last + 1]))
        offset = text.find(term, offset + 1)
    return list(windows.values())


def export(document, output, audio=None, terms=()):
    settings = {**document, 'bilingual': True}
    duration = None
    if audio is not None:
        with wave.open(str(audio), 'rb') as stream:
            duration = stream.getnframes() / stream.getframerate()
    cues = validate_captions(settings)
    # Aligned times are usually rounded to the nearest millisecond.
    if duration is not None and cues[-1]['end'] > duration + .001:
        raise ValueError('字幕时间超出所选 WAV，请核对声音版本')
    english = [{'start': c['start'], 'end': c['end'], 'text': c['en']} for c in cues]
    files = {'中英双语字幕.srt': srt_text(cues), '英文字幕.srt': srt_text(english)}
    if terms:
        if duration is None:
            raise ValueError('--term 需要 --audio 指向本版 WAV')
        groups = {}
        for term in terms:
            term = term.strip()
            if not term:
                raise ValueError('试听词不能为空')
            matches = term_windows(cues, term)
            if not matches:
                raise ValueError(f'字幕中未找到「{term}」，请核对显示稿中的正字')
            groups[term] = matches
        files['地名逐句试听.html'] = listening_page(groups, audio, output, duration)
    output.mkdir(parents=True, exist_ok=True)
    for name, contents in files.items():
        (output / name).write_text(contents, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captions', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--audio', type=Path)
    parser.add_argument('--term', action='append', default=[])
    args = parser.parse_args()
    try:
        document = json.loads(args.captions.read_text(encoding='utf-8'))
        if not isinstance(document, dict):
            raise ValueError('输入 JSON 应为含 captions 数组的对象')
        export(document, args.output, args.audio, args.term)
    except (OSError, ValueError, wave.Error, EOFError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
