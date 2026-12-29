#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

"""Add reviewed captions to a local MP4, preserving audio and the full picture.

Burn mode overlays the original skill's rounded dark caption box on the full
picture. Scene layouts must leave room for captions; no scale, crop or pad is used.
Sidecar mode copies the MP4 unchanged alongside the SRT. SRT-only mode writes
subtitles from reviewed cues without requiring a video.
This validates timing structure, not ASR accuracy, pronunciation or listening.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from decimal import Decimal, ROUND_HALF_UP
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote
import unicodedata


def listening_page(groups, audio, output, duration, *, title='地名逐句试听'):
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
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>body{{max-width:48rem;margin:auto;padding:1.2rem;font:1rem/1.6 system-ui}}
audio{{width:100%}}button{{font:inherit;text-align:left;padding:.45rem;cursor:pointer}}</style>
<h1>{html.escape(title)}</h1><audio controls preload="metadata" src="{src}"></audio>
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


def finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label} must be a finite number')
    try:
        valid = math.isfinite(value) and value >= 0
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f'{label} must be finite and nonnegative')
    return value


def ticks(seconds, precision):
    return int((Decimal(str(seconds)) * precision).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def timestamp(seconds, *, ass=False):
    precision = 100 if ass else 1000
    value = ticks(seconds, precision)
    hours, value = divmod(value, 3600 * precision)
    minutes, value = divmod(value, 60 * precision)
    whole, fraction = divmod(value, precision)
    return (f'{hours}:{minutes:02d}:{whole:02d}.{fraction:02d}' if ass else
            f'{hours:02d}:{minutes:02d}:{whole:02d},{fraction:03d}')


# Match numbers, names and author-supplied terms independently on the original
# line. A keyword may cover only part of a number or name, e.g. "3.5" in -3.5%.
def protected_spans(text, terms):
    patterns = [r'[-+−－]?\d+(?:[.．/,:：–-]\d+)*(?:[%％‰℃]|°[CF])?',
                r"[A-Za-z0-9]+(?:[.'’_-][A-Za-z0-9]+)*#?"]
    if terms:
        patterns.append('|'.join(map(re.escape, sorted(set(terms), key=len, reverse=True))))
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            yield match.span()


def caption_terms(cue):
    return [*cue.get('keywords', ()), *cue.get('protectedTerms', ())]


def wrap_caption(text, terms, max_width=22, measure=len):
    """Keep authored line breaks, or balance two lines without cutting a protected span."""
    if '\n' in text or measure(text) <= max_width:
        return text
    blocked = {i for start, end in protected_spans(text, terms) for i in range(start + 1, end)}
    choices = (i for i in range(1, len(text)) if i not in blocked and text[:i].strip() and text[i:].strip())
    split = min(choices, key=lambda i: max(measure(text[:i]), measure(text[i:])), default=None)
    return text if split is None else text[:split] + '\n' + text[split:]


def validate_captions(document):
    if not isinstance(document, dict) or not isinstance(document.get('captions'), list) or not document['captions']:
        raise ValueError('Expected a nonempty captions array')
    result = []
    previous_end = 0
    duration = document.get('duration')
    bilingual = document.get('bilingual', any(
        isinstance(cue, dict) and 'en' in cue for cue in document['captions']))
    if not isinstance(bilingual, bool):
        raise ValueError('bilingual must be true or false')
    if duration is not None:
        finite(duration, 'duration')
        if duration <= 0:
            raise ValueError('duration must be positive')
    for index, cue in enumerate(document['captions']):
        if not isinstance(cue, dict):
            raise ValueError(f'Caption {index} must be an object')
        start, end = finite(cue.get('start'), 'start'), finite(cue.get('end'), 'end')
        if end <= start or start < previous_end or (duration is not None and end > duration):
            raise ValueError('Captions must be ordered, nonoverlapping and within duration')
        if ticks(end, 100) <= ticks(start, 100):
            raise ValueError('Caption is too short for ASS centisecond timing')
        value = cue.get('text')
        if not isinstance(value, str) or not value.strip():
            raise ValueError('Caption text must be nonempty')
        if any(ord(c) < 32 and c != '\n' for c in value):
            raise ValueError('Caption text has unsupported control characters')
        lines = value.split('\n')
        if len(lines) > 2 or any(not line.strip() for line in lines) or len(value.replace('\n', '')) > 44:
            raise ValueError('Use at most two nonempty lines and 44 characters')
        normalized = {'start': start, 'end': end, 'text': value}
        for key in ('keywords', 'keywordsEn', 'protectedTerms'):
            words = cue.get(key, document.get(key, []))
            if not isinstance(words, list) or any(not isinstance(w, str) or not w.strip() for w in words):
                raise ValueError(f'{key} must be a list of nonempty strings')
            if words or (bilingual and key != 'protectedTerms'):
                normalized[key] = words
        if bilingual:
            english = cue.get('en')
            if (len(lines) != 1 or not isinstance(english, str) or not english.strip()
                    or any(ord(char) < 32 for char in english)):
                raise ValueError('Bilingual captions need one Chinese line and one English line per cue')
            normalized['en'] = english
        else:
            normalized['text'] = wrap_caption(value, caption_terms(normalized))
        result.append(normalized)
        previous_end = end
    return result


def ass_escape(value):
    # ASS has no reliable literal escape for every override syntax. Use visible
    # full-width glyphs for these three characters; SRT retains the original text.
    value = value.replace('\\', '＼').replace('{', '｛').replace('}', '｝')
    return value.replace('\n', r'\N')


def display_text(text, keywords=()):
    """Clean the primary subtitle line while preserving English-only tracks and meaningful symbols."""
    if re.search('[A-Za-z]', text) and not re.search(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af，。！？；、：]', text):
        return text
    keep = {i for start, end in protected_spans(text, keywords) for i in range(start, end)}
    cleaned = ''.join(' ' if i not in keep and unicodedata.category(c).startswith('P') else c
                      for i, c in enumerate(text))
    cleaned = re.sub(r'[^\S\n]+', ' ', cleaned)
    return re.sub(r' ?\n ?', '\n', cleaned).strip()


def display_cues(cues):
    rows = []
    for cue in cues:
        text = display_text(cue['text'], caption_terms(cue))
        if not text:
            raise ValueError('字幕去掉标点后不能为空')
        rows.append(dict(cue, text=text))
    return rows


def srt_text(captions, *, language=None, keep_punctuation=False):
    if language != "en" and not keep_punctuation:
        captions = display_cues(captions)
    entries = []
    for i, cue in enumerate(captions, 1):
        text = cue['text'] + ('\n' + cue['en'] if 'en' in cue else '')
        entries.append(f'{i}\n{timestamp(cue["start"])} --> {timestamp(cue["end"])}\n'
                       f'{html.escape(text, quote=False)}\n')
    return '\n'.join(entries)


def text_width(text, font_size, font_file=None):
    """Measure the selected font, or conservatively estimate full/half-width glyphs."""
    if font_file is not None:
        if not Path(font_file).is_file():
            raise ValueError('Font file must be an existing local file')
        try:
            from PIL import ImageFont
        except ImportError as error:
            raise ValueError('Measuring --font-file requires the existing Pillow dependency') from error
        font = ImageFont.truetype(str(font_file), font_size)
        # Leave a little slack for weight 600 and shaping differences in libass.
        return math.ceil(font.getlength(text) * 1.04)
    units = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        if unicodedata.east_asian_width(char) in {'W', 'F', 'A'} or not char.isascii():
            units += 1
        elif char in 'MW@#%&':
            units += 1
        elif char in ' il.,:;!|\'`':
            units += .45
        else:
            units += .8
    return math.ceil(units * font_size)


def rounded_box(width, height, radius=12):
    """ASS vector path in local coordinates; cubic arcs avoid square ASS borders."""
    r, k = radius, radius * .55228475
    return (f'm {r} 0 l {width-r} 0 '
            f'b {width-r+k:.2f} 0 {width} {r-k:.2f} {width} {r} '
            f'l {width} {height-r} '
            f'b {width} {height-r+k:.2f} {width-r+k:.2f} {height} {width-r} {height} '
            f'l {r} {height} '
            f'b {r-k:.2f} {height} 0 {height-r+k:.2f} 0 {height-r} '
            f'l 0 {r} b 0 {r-k:.2f} {r-k:.2f} 0 {r} 0')


def highlight(text, keywords):
    if not keywords:
        return ass_escape(text)
    pattern = '|'.join(re.escape(word) for word in sorted(keywords, key=len, reverse=True))
    result, end = [], 0
    for match in re.finditer(pattern, text, re.IGNORECASE):
        result.append(ass_escape(text[end:match.start()]))
        result.append(r'{\1c&H8CE1FF&}' + ass_escape(match[0]) + r'{\1c}')
        end = match.end()
    return ''.join(result) + ass_escape(text[end:])


def default_ass_font():
    # On macOS with on-demand PingFang, libass can silently choose Helvetica
    # for Chinese text. Use the installed system Heiti face in that case.
    fonts = Path('/System/Library/Fonts')
    if (fonts / 'STHeiti Medium.ttc').is_file() and not (fonts / 'PingFang.ttc').is_file():
        return 'Heiti SC'
    return 'PingFang SC'


def ass_text(captions, font_name=None, font_size=40, font_file=None, *, play_res=(1920, 1080)):
    if font_name is None:
        font_name = default_ass_font()
    if not isinstance(font_name, str) or not font_name.strip() or any(c in font_name for c in ',\r\n{}\\'):
        raise ValueError('Font name must be plain text without ASS delimiters')
    if isinstance(font_size, bool) or not isinstance(font_size, int) or not 20 <= font_size <= 48:
        raise ValueError('Font size must be an integer from 20 to 48')
    captions = display_cues(validate_captions({'captions': captions}))
    canvas_w, canvas_h = play_res
    header = (f'[Script Info]\nScriptType: v4.00+\nPlayResX: {canvas_w}\nPlayResY: {canvas_h}\n'
              'WrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n'
              'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, '
              'Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, '
              'Alignment, MarginL, MarginR, MarginV, Encoding\n'
              f'Style: Default,{font_name},{font_size},&H00F3FAFD,&H00F3FAFD,&H000A1217,&H000A1217,'
              '0,0,0,0,100,100,-0.4,0,1,0,0,5,0,0,0,1\n\n[Events]\n'
              'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n')
    events = []
    for cue in captions:
        lines = cue['text'].split('\n')
        bilingual = 'en' in cue
        sizes = [font_size] * len(lines)
        if bilingual:
            lines.append(cue['en'])
            sizes.append(round(font_size * .65))
        # Match Captions in assets/remotion/src/video.jsx: 60px line boxes,
        # 14/28px padding, 12px corner radius and 7% (~76px) bottom margin.
        width = max(text_width(line, size, font_file) for line, size in zip(lines, sizes)) + 56
        if width > 1920 * .86 * .72:
            raise ValueError('Caption is wider than the original skill safe width; split at word timestamps')
        line_heights = [55, 37] if bilingual else [60] * len(lines)
        padding = 8 if bilingual else 14
        height = sum(line_heights) + padding * 2
        x, y = (canvas_w - width) / 2, canvas_h - (27 if bilingual else 76) - height
        interval = f'{timestamp(cue["start"], ass=True)},{timestamp(cue["end"], ass=True)}'
        background = (rf'{{\an7\pos({x:.1f},{y})\p1\bord0\shad0'
                      r'\1c&H0A1217&\1a&H11&}' + rounded_box(width, height) + r'{\p0}')
        events.append(f'Dialogue: 0,{interval},Default,,0,0,0,,{background}\n')
        for index, line in enumerate(lines):
            center = round(y + padding + sum(line_heights[:index]) + line_heights[index] / 2)
            size = rf'\fs{sizes[index]}' if bilingual else ''
            tags = rf'{{\an5\pos({canvas_w // 2},{center})\b600\bord0\shad0{size}}}'
            text = highlight(line, cue['keywords' if index == 0 else 'keywordsEn']) if bilingual else ass_escape(line)
            events.append(f'Dialogue: 1,{interval},Default,,0,0,0,,{tags}{text}\n')
    return header + ''.join(events)


def build_command(ffmpeg, video, output):
    # The fixed local ASS basename is resolved in the temporary working directory;
    # arbitrary user paths never enter filter syntax. Preserve every source pixel
    # position, frame dimension and sample aspect ratio; ASS only adds captions.
    filters = 'ass=filename=captions.ass:fontsdir=fonts'
    return [str(ffmpeg), '-hide_banner', '-v', 'error', '-n', '-i', str(Path(video).resolve()),
            '-map', '0:v:0', '-map', '0:a?', '-vf', filters, '-c:v', 'libx264', '-preset', 'fast',
            '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', str(output)]


def validate_paths(video, output, srt):
    video = Path(video).resolve()
    output, srt = Path(output).absolute(), Path(srt).absolute()
    if not video.is_file() or video.stat().st_size <= 0 or video.suffix.lower() != '.mp4':
        raise ValueError('Input must be a nonempty local MP4')
    if output.suffix.lower() != '.mp4' or srt.suffix.lower() != '.srt':
        raise ValueError('Use .mp4 video output and .srt subtitle output')
    if len({video, output.resolve(), srt.resolve()}) != 3:
        raise ValueError('Input and output paths must be distinct')
    for path in [output, srt]:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f'Preserve existing output: {path}')
    return video, output, srt


def render(video, captions, output, srt, *, mode='burn', ffmpeg='ffmpeg', font_name=None, font_size=40, font_file=None):
    if mode not in {'burn', 'sidecar'}:
        raise ValueError('Choose burn or sidecar')
    video, output, srt = validate_paths(video, output, srt)
    captions = validate_captions({'captions': captions})
    if mode == 'burn':
        ass = ass_text(captions, font_name, font_size, font_file)
    output.parent.mkdir(parents=True, exist_ok=True)
    srt.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        video_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='.captions-', dir=output.parent)))
        srt_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='.captions-', dir=srt.parent)))
        temporary_video, temporary_srt = video_dir/'video.mp4', srt_dir/'captions.srt'
        temporary_srt.write_text(srt_text(captions), encoding='utf-8')
        if mode == 'sidecar':
            shutil.copyfile(video, temporary_video)
        else:
            (video_dir/'captions.ass').write_text(ass, encoding='utf-8')
            (video_dir/'fonts').mkdir()
            if font_file is not None:
                shutil.copyfile(font_file, video_dir/'fonts'/Path(font_file).name)
            result = subprocess.run(build_command(ffmpeg, video, temporary_video), cwd=video_dir,
                                    capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError('FFmpeg caption render failed: ' + result.stderr[-2000:])
            if not temporary_video.is_file() or temporary_video.stat().st_size == 0:
                raise RuntimeError('FFmpeg produced no video')
        # Each target is published exclusively. A concurrent writer is never replaced.
        original = temporary_video.stat()
        os.link(temporary_video, output)
        try:
            os.link(temporary_srt, srt)
        except OSError:
            # The temporary file shares the same inode, so compare to its pre-link
            # metadata to also preserve in-place edits by a concurrent writer.
            try:
                current = output.lstat()
                if (os.path.samestat(current, original) and current.st_size == original.st_size
                        and current.st_mtime_ns == original.st_mtime_ns):
                    output.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                raise RuntimeError(f'Could not publish {srt} or roll back {output}. '
                                   'Inspect both paths before retrying.') from cleanup_error
            raise
    return {'output': str(output), 'srt': str(srt), 'mode': mode,
            'burned_narration_subtitles': mode == 'burn', 'captions': len(captions),
            'audio_changed': False, 'quality_assessed': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', help='Source MP4 for burn or sidecar')
    parser.add_argument('--captions', required=True, help='Reviewed captions JSON; timestamps in seconds')
    parser.add_argument('--output', help='New MP4 for burn or sidecar')
    parser.add_argument('--srt', required=True)
    parser.add_argument('--mode', choices=['burn', 'sidecar', 'srt-only'], default='burn')
    parser.add_argument('--keep-punctuation', action='store_true',
                        help='Preserve authored punctuation for a standalone SRT')
    parser.add_argument('--ffmpeg', default=os.environ.get('FFMPEG_BIN', 'ffmpeg'))
    parser.add_argument('--font-name')
    parser.add_argument('--font-size', type=int, default=40)
    parser.add_argument('--font-file', help='Optional local font for measurement and libass; name must match --font-name')
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args(argv)
    if args.mode == 'srt-only':
        if args.video or args.output:
            parser.error('srt-only takes --captions and --srt without MP4 paths')
    elif not args.video or not args.output or args.keep_punctuation:
        parser.error('burn and sidecar require --video and --output; --keep-punctuation is for srt-only')
    try:
        captions = validate_captions(json.loads(Path(args.captions).read_text(encoding='utf-8')))
        result = {'valid': True, 'captions': len(captions), 'quality_assessed': False}
        if args.mode == 'srt-only':
            path = Path(args.srt)
            if path.suffix.lower() != '.srt' or path.exists() or path.is_symlink():
                raise ValueError('Use a new .srt output path')
            text = srt_text(captions, keep_punctuation=args.keep_punctuation)
            if not args.validate_only:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('x', encoding='utf-8') as stream:
                    stream.write(text)
                result.update(mode=args.mode, srt=str(path))
        elif args.validate_only:
            validate_paths(args.video, args.output, args.srt)
            if args.mode == 'burn':
                ass_text(captions, args.font_name, args.font_size, args.font_file)
            else:
                srt_text(captions)
        else:
            result = render(args.video, captions, args.output, args.srt, mode=args.mode,
                            ffmpeg=args.ffmpeg, font_name=args.font_name, font_size=args.font_size,
                            font_file=args.font_file)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, RuntimeError, UnicodeError) as error:
        parser.exit(1, f'{type(error).__name__}: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
