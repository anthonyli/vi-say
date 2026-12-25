#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Export paired city-story subtitles and index every line containing a reviewed name."""
import argparse
from bisect import bisect_right
import json
import wave
from pathlib import Path

from render_captions import listening_page, srt_text, validate_captions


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


def listening_groups(cues, terms):
    """Resolve listening links before baking any pictures, using the same text as the final page."""
    if not isinstance(terms, (list, tuple)):
        raise ValueError('terms 需要试听词数组')
    groups = {}
    for term in terms:
        if not isinstance(term, str) or not term.strip():
            raise ValueError('试听词不能为空')
        term = term.strip()
        matches = term_windows(cues, term)
        if not matches:
            raise ValueError(f'字幕中未找到「{term}」，请核对显示稿中的正字')
        groups[term] = matches
    return groups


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
    files = {'中英双语字幕.srt': srt_text(cues), '英文字幕.srt': srt_text(english, language="en")}
    if terms:
        if duration is None:
            raise ValueError('--term 需要 --audio 指向本版 WAV')
        groups = listening_groups(cues, terms)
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
