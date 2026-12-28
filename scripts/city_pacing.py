# SPDX-License-Identifier: Apache-2.0
"""Match the cadence of a voiced city film by extending recorded breaths in a dry take."""
import argparse
from bisect import bisect_right
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
import wave

from render_captions import validate_captions

DEFAULT_PACING = dict(target=4.78, pause=.46)


def spoken_count(cues):
    return sum(len(re.findall(r'[〇㐀-䶿一-鿿0-9０-９]', cue['text'])) for cue in cues)


def quiet_intervals(source, frames):
    """Measure the dry track in 10 ms windows, keeping only one second of PCM."""
    import numpy as np

    rate, width, channels = source.getframerate(), source.getsampwidth(), source.getnchannels()
    if width not in (2, 3, 4) or rate < 100 or frames < rate / 100:
        raise ValueError('口播节奏检查需要有效的 16/24/32 位 PCM 纯旁白')
    # Absolute boundaries avoid rounding drift at e.g. 22050 Hz.
    boundaries = np.rint(np.arange(101) * rate / 100).astype(int)
    windows = []
    for start in range(0, frames, rate):
        n = min(rate, frames - start)
        raw = source.readframes(n)
        if len(raw) != n * width * channels:
            raise ValueError('纯旁白 WAV 不完整')
        if width == 3:
            padded = np.zeros((n * channels, 4), dtype='u1')
            padded[:, 1:] = np.frombuffer(raw, 'u1').reshape(-1, 3)
            pcm = padded.view('<i4')
        else:
            pcm = np.frombuffer(raw, f'<i{width}')
        power = np.square(pcm.astype(float)).reshape(n, channels).mean(axis=1)
        offsets = boundaries[boundaries < n]
        windows.append(np.add.reduceat(power, offsets) / np.diff(np.r_[offsets, n]))
    rms = np.sqrt(np.concatenate(windows))
    reference = np.percentile(rms, 95)
    if reference <= 0:
        raise ValueError('纯旁白没有足够的可测发音')
    quiet = rms < reference * 10**(-24/20)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    for left, right in edges:
        duration = min(right / 100, frames / rate) - left / 100
        if duration >= .18 - 1e-8:
            yield round(float(duration), 6), left == 0 or right == len(rms)


def audit_pace(plan, base, *, aligned=None):
    """Check speed AND spacing before rendering. Never modify audio or timings."""
    import numpy as np

    settings = plan.get('pacing', {})
    if not isinstance(settings, dict) or settings.keys() - DEFAULT_PACING.keys():
        raise ValueError('pacing 请使用 target（每秒字数）和 pause（换气中位秒数）')
    reference = DEFAULT_PACING | settings
    if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in reference.values()):
        raise ValueError('pacing.target 和 pacing.pause 必须是正数')
    target, pause = reference['target'], reference['pause']
    if aligned is None:
        aligned = json.loads((base / plan['captions']).read_text(encoding='utf-8-sig'))
    audio = base / (plan.get('voice_only') or plan['audio'])
    with audio.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != aligned.get('audio_sha256'):
            raise ValueError('节奏检查需要与字幕绑定的纯旁白')
    with wave.open(str(audio), 'rb') as source:
        rate = source.getframerate()
        cues = validate_captions(dict(aligned, duration=source.getnframes() / rate + .01))
        count = spoken_count(cues)
        if not count:
            raise ValueError('口播节奏检查需要中文旁白字幕')
        # Exclude credits, music-only tails and long silent holds. They must
        # never make a rushed read appear to match the series cadence.
        frames = min(source.getnframes(), round(cues[-1]['end'] * rate))
        gaps, holds = [], 0.
        for seconds, at_edge in quiet_intervals(source, frames):
            if seconds > max(1.2, 2.5 * pause):
                holds += seconds
            elif not at_edge:
                gaps.append(seconds)
    duration = frames / rate - holds
    speed = count / duration
    median = float(np.median(gaps)) if gaps else None
    issues = []
    if speed > target * 1.08:
        issues.append(f'口播过快，每秒 {speed:.2f} 字，参考 {target:g} 字')
    if len(gaps) >= 3 and median < pause * .8:
        issues.append(f'换气过短，中位 {median:.2f} 秒，参考 {pause:g} 秒')
    if duration >= 15 and not gaps:
        issues.append('未测到句间换气，请核对纯旁白 voice_only，勿使用带配乐的终混')
    if issues:
        raise ValueError('。'.join(issues) + '。请复听原声，按句界调整停顿或重录后重新对齐字幕')
    return dict(reference=reference, seconds=round(duration, 6), characters=count,
                chars_per_second=round(speed, 3), pauses=len(gaps), pause_median=median,
                pause_seconds=round(sum(gaps), 3), excluded_holds=round(holds, 3),
                chars_per_active_second=round(count / (duration - sum(gaps)), 3))


def break_marks(cues, group_ends):
    """Candidate clause boundaries in seconds. Never split on a word timestamp alone."""
    marks = []
    for cue in cues:
        chars = cue.get('characters', [])
        n = 0
        for char in cue['text']:
            if char.isalnum():
                n += 1
            if char not in '，、：；。！？…,.!?;:' or not 0 < n < len(chars):
                continue
            middle = (chars[n-1]['end'] + chars[n]['start']) / 2
            marks.append((middle, .24 if char in '。！？…!?.' else .09, cue['id']))
        end = cue.get('speechEnd', chars[-1]['end'] if chars else cue['end'])
        weight = .24 if cue['text'].rstrip('”」』）').endswith(tuple('。！？…!?.')) else .165
        if cue['id'] in group_ends:
            weight = .275
        marks.append(((end + cue['end']) / 2, weight, cue['id']))
    return marks


def find_breaths(pcm, rate, marks):
    import numpy as np

    block = round(rate * .005)
    # Estimate the noise floor on the dry microphone track, never the mix.
    power = (pcm[:len(pcm)//block*block].reshape(-1, block).astype(float)**2).mean(axis=1)
    quiet = power < min(182**2, np.percentile(power, 95) * .00398)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    choices = {}
    span = round(rate * .003)
    for left, right in edges:
        if left == 0 or right == len(power):
            continue
        a, b = int(left)*block, int(right)*block
        if not .11 <= (b-a)/rate < .85:
            continue
        t = (a+b)/(2*rate)
        key = min(range(len(marks)), key=lambda k: abs(marks[k][0]-t))
        center, weight, cue = marks[key]
        delta = abs(center-t)
        if delta > min(.26, (b-a)/(2*rate)+.08):
            continue
        mid = (a+b)//2
        radius = round(.022*rate)
        lo = mid-radius
        energy = np.convolve(pcm[lo:mid+radius].astype(float)**2, np.ones(span)/span, mode='valid')
        index = int(np.argmin(energy))
        if energy[index] >= 220**2 or key in choices and choices[key][0] < delta:
            continue
        choices[key] = (delta, dict(at=lo+index+span//2, weight=weight, cue=cue, gap=(b-a)/rate))
    return sorted((v[1] for v in choices.values()), key=lambda x: x['at'])


def extend(pcm, rate, edits, extra):
    import numpy as np

    total = sum(e['weight'] for e in edits)
    if extra <= 0 or not total or extra > rate*total*1.8:
        raise ValueError('请核对目标字速和实际换气点，不能靠压缩发音或拉长少数空隙来凑时长')
    parts = []
    cursor = offset = 0
    running = 0
    for edit in edits:
        pos = edit['at']
        running += edit['weight']
        count = round(extra*running/total)-offset
        if count < 2 or count/rate + edit['gap'] > 1.2:
            raise ValueError('请试听并调整停顿 ' + str(edit['cue']))
        pad = np.zeros(count, dtype='<i2')
        ramp = min(round(.00292*rate), count//3)
        if ramp:
            pad[:ramp] = np.linspace(pcm[pos-1], 0, ramp)
            pad[-ramp:] = np.linspace(0, pcm[pos], ramp)
        parts.extend((pcm[cursor:pos], pad))
        cursor = pos
        offset += count
        edit.update(added=count, cumulative=offset)
    parts.append(pcm[cursor:])
    return np.concatenate(parts)


def shifted(document, edits, rate):
    points = [e['at'] for e in edits]
    offsets = [0] + [e['cumulative'] for e in edits]
    def move(t):
        return round(t + offsets[bisect_right(points, round(t*rate))]/rate, 8)

    updated = deepcopy(document)
    for cue in updated['captions']:
        for item in (cue, *cue.get('characters', [])):
            for key in ('start', 'end', 'speechEnd'):
                if key in item:
                    item[key] = move(item[key])
    if 'characters' in updated:
        updated['characters'] = [c for cue in updated['captions'] for c in cue['characters']]
    return updated


def pace(audio, aligned, output, target=DEFAULT_PACING['target'], group_ends=()):
    import numpy as np

    doc = json.loads(aligned.read_text(encoding='utf-8-sig'))
    if hashlib.sha256(audio.read_bytes()).hexdigest() != doc.get('audio_sha256'):
        raise ValueError('请提供与对齐字幕绑定的纯旁白')
    with wave.open(str(audio), 'rb') as source:
        if (source.getsampwidth(), source.getnchannels()) != (2, 1):
            raise ValueError('请使用单声道 16 位 PCM 纯旁白')
        rate = source.getframerate()
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype='<i2')
    validate_captions(dict(doc, duration=len(pcm)/rate, bilingual=True))
    cues = doc['captions']
    count = spoken_count(cues)
    if not math.isfinite(target) or target <= 0 or not count:
        raise ValueError('请核对中文口播及目标字速')
    edits = find_breaths(pcm, rate, break_marks(cues, group_ends))
    new = extend(pcm, rate, edits, round(count/target*rate)-len(pcm))
    revised = shifted(doc, edits, rate)
    revised.update(duration=len(new)/rate, timing_provenance=dict(
        source='PCM pause insertions', original_audio_sha256=doc['audio_sha256'],
        original_caption_sha256=hashlib.sha256(aligned.read_bytes()).hexdigest(),
        edits='停顿.json'))
    revised.pop('verification', None)
    validate_captions(dict(revised, bilingual=True))
    report = dict(rate=rate, characters=count, duration=len(new)/rate, before=len(pcm)/rate,
                  pauses=len(edits), target=target, source=doc['audio_sha256'])
    output.mkdir(parents=True, exist_ok=False)
    dest = output/'旁白.wav'
    with wave.open(str(dest), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(new.tobytes())
    revised['audio_sha256'] = hashlib.sha256(dest.read_bytes()).hexdigest()
    for filename, data in [('停顿.json', dict(report, edits=edits, audio_sha256=revised['audio_sha256'])),
                           ('对齐字幕.json', revised)]:
        (output/filename).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('audio', type=Path)
    parser.add_argument('aligned', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target', type=float, default=DEFAULT_PACING['target'], help='汉字和数字每秒，计入换气，排除署名')
    parser.add_argument('--group-ends', nargs='*', default=[], help='录音组最后一句的 id')
    args = parser.parse_args()
    print(pace(args.audio, args.aligned, args.output, args.target, args.group_ends))
