#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Validate recorded-comic timing and PCM16 audio; never certify listening quality."""
import argparse
import array
import json
import math
from pathlib import Path
import sys
import wave

if __package__:
    from .audio_timing import count_frames_and_secs
else:
    from audio_timing import count_frames_and_secs


def audio_gaps(audio, duration):
    with wave.open(str(audio), 'rb') as stream:
        if stream.getsampwidth() != 2:
            raise ValueError('Narration check requires PCM16 WAV')
        rate, channels = stream.getframerate(), stream.getnchannels()
        seconds = stream.getnframes() / rate
        samples = array.array('h', stream.readframes(stream.getnframes()))
    if sys.byteorder != 'little':
        samples.byteswap()
    step = max(1, round(rate * .01)) * channels
    quiet = []
    for offset in range(0, len(samples), step):
        block = samples[offset:offset + step]
        quiet.append(math.sqrt(sum(x*x for x in block) / len(block)) < 32768 * 10**(-45/20))
    audible = bool(quiet) and not all(quiet)
    quiet.extend([True] * max(0, math.ceil((duration - seconds) / .01)))
    gaps, start = [], None
    for index, silent in enumerate(quiet + [False]):
        if silent and start is None:
            start = index
        elif not silent and start is not None:
            if (index - start) * .01 > 1.2:
                gaps.append([round(start * .01, 2), round(index * .01, 2)])
            start = None
    return gaps, audible, seconds


def validate_silent_windows(doc):
    """Validate explicitly requested silence, not an exemption for missing narration."""
    duration = doc['duration']
    windows = doc.get('silentWindows', [])
    previous_end = 0
    for window in windows:
        start, end = window.get('start'), window.get('end')
        if (not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                    and math.isfinite(x) for x in (start, end))
                or not previous_end <= start < end <= duration):
            raise ValueError('Silent windows must be bounded, chronological and non-overlapping')
        previous_end = end
        if not isinstance(window.get('user_request'), str) or not window['user_request'].strip():
            raise ValueError('Silent windows require the actual request to retain silence')
        if window.get('kind') == 'demo':
            reason = window.get('reason')
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError('A silent demo needs its actual purpose in reason')
            # RecordedComic plays one source continuously after its cover.
            first = doc.get('coverFrames', 0) / 30
            last = first + doc.get('videoFrames', 0) / 30
            if start < first or end > last:
                raise ValueError('Silent demo must stay within continuous source footage')
    return windows


def silence_spans(windows):
    """Join touching windows before applying measurement tolerance at the outer edges."""
    spans = []
    for window in windows:
        start, end = window['start'], window['end']
        if spans and spans[-1][1] == start:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return spans


def check(path, audio_override=None, verify_video=False):
    path = Path(path)
    doc = json.loads(path.read_text())
    errors = []
    duration = doc['duration']
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError('duration must be finite and positive')
    if doc.get('fps', 30) != 30:
        errors.append('RecordedComic supports 30 fps only')
    cover_frames, video_frames = doc.get('coverFrames', 0), doc.get('videoFrames', 0)
    cover = doc.get('cover', {})
    if not isinstance(cover, dict) or not cover.get('title') or not isinstance(cover_frames, int) or cover_frames <= 0:
        errors.append('Missing opening cover')
    elif not cover.get('image') and not isinstance(cover.get('bricks'), list):
        errors.append('Code-rendered cover requires a cover.bricks array')
    if not isinstance(doc.get('steps'), list):
        errors.append('RecordedComic requires a steps array')
    if not isinstance(video_frames, int) or video_frames <= 0:
        errors.append('Invalid videoFrames')
    elif duration * 30 + .01 < cover_frames + video_frames:
        errors.append('Timeline truncates recorded footage')
    if verify_video:
        source = path.parent / 'public' / doc['video']
        frames, source_seconds = count_frames_and_secs(source)
        if frames != video_frames or abs(source_seconds - video_frames / 30) > .1:
            errors.append('Source video frame count or timing differs from declared 30fps footage')
    cues = doc.get('captions', [])
    options = doc.get('captionOptions', {})
    if any(key in options for key in ('keywords', 'keywordsEn', 'bilingual')):
        errors.append('captionOptions cannot override caption content or disable bilingual highlighting')
    if not isinstance(cues, list) or not cues:
        errors.append('Missing bilingual captions')
        cues = []
    keys = doc.get('keywords', [])
    matched = False
    previous_end = 0
    for index, cue in enumerate(cues):
        if not isinstance(cue, dict):
            errors.append(f'captions[{index}] must be an object')
            continue
        for field in ('text', 'en'):
            value = cue.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f'Missing bilingual captions: captions[{index}].{field} must be a nonempty string')
        if isinstance(cue.get('text'), str):
            text = cue['text'].casefold()
            matched |= any(isinstance(k, str) and k.strip() and k.casefold() in text
                           for k in cue.get('keywords', keys) or [])
        start, end = cue.get('start', -1), cue.get('end', -1)
        if not (previous_end <= start < end <= duration):
            errors.append('Invalid, overlapping or unordered caption interval')
        previous_end = end
    if not keys or not matched:
        errors.append('No visible caption keyword match')
    audio = Path(audio_override) if audio_override else path.parent / doc['audioFile']
    gaps, audible, seconds = audio_gaps(audio, duration)
    if not audible:
        errors.append('Narration contains no audible signal')
    if seconds > duration + .1:
        errors.append('Narration is truncated by the timeline')
    if seconds < duration - .03:
        errors.append('Audio file ends before the timeline; intentional silence must exist in the mix')
    uncovered = []
    windows = validate_silent_windows(doc)
    spans = silence_spans(windows)
    for start, end in gaps:
        if not any(left <= start + .03 and right >= end - .03 for left, right in spans):
            uncovered.append([start, end])
    if uncovered:
        errors.append(f'Narration silence exceeds 1.2s: {uncovered}')
    return {'complete': not errors, 'errors': errors, 'silences': gaps,
            'intentional_silence': windows, 'source_media_checked': verify_video,
            'audio_duration': seconds, 'listening_assessed': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('timeline', type=Path)
    args = parser.parse_args(argv)
    try:
        result = check(args.timeline, verify_video=True)
    except (OSError, ValueError, KeyError, TypeError, wave.Error) as exc:
        parser.exit(2, str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
