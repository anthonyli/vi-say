#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Find single-frame brightness blocks in a constant-frame-rate city film."""

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from audio_timing import ffmpeg
from preview_versions import file_hash


def flash_box(previous, current, following):
    """Return the strongest suspect tile as [x, y, width, height] in scan pixels.

    Use signed arithmetic. A flash departs from *both* neighbours, then the
    background returns. Moving edges usually leave different neighbours.
    """
    frames = previous, current, following
    if any(f.shape != current.shape or f.ndim != 2 or f.dtype != np.uint8 for f in frames):
        raise ValueError('请传入三幅尺寸相同的 uint8 灰度图')
    h, w = current.shape
    a, b, c = (f.astype(np.int16) for f in frames)
    change = np.abs(a - c)
    spike = (np.maximum(b - np.maximum(a, c), np.minimum(a, c) - b) >= 76) & (change <= 32)
    # Recover the location, not just a whole-frame mean that hides small tears.
    tile, step = 8, 4
    y, x = np.nonzero(spike)
    if len(x) < tile * tile // 2:
        return None
    # Overlap by half a tile so a block straddling four corners is still seen.
    rows, cols = h // step + 2, w // step + 2
    bins = np.bincount((y // step) * cols + x // step, minlength=rows * cols).reshape(rows, cols)
    hits = (bins[:-1, :-1] + bins[1:, :-1] + bins[:-1, 1:] + bins[1:, 1:]).ravel()
    tiles = np.flatnonzero(hits >= tile * tile // 2)
    for idx in tiles[np.argsort(-hits[tiles])]:
        row, col = divmod(int(idx), cols - 1)
        x0, y0 = col * step, row * step
        # A fast traveller can cross a tile within one frame. Its departure
        # and arrival create nearby changes between the two outer frames.
        around = np.s_[max(0, y0-2*tile):y0+3*tile, max(0, x0-2*tile):x0+3*tile]
        if np.count_nonzero(change[around] > 60) > np.count_nonzero(spike[around]):
            continue
        return [x0, y0, min(tile, w-x0), min(tile, h-y0)]
    return None


def scan_frames(frames, fps, *, first_frame=0, start=0, end=None, cuts=()):
    """Scan a stream of consecutive luma frames. A cut is the first new frame."""
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError('无效的帧率')
    cuts = set(cuts)
    checked = decoded = 0
    candidates = []
    old = prev = None
    for index, frame in enumerate(frames, first_frame):
        decoded += 1
        middle = index - 1
        t = middle / fps
        if (old is not None and start <= t and (end is None or t < end)
                and index not in cuts and middle not in cuts):
            checked += 1
            box = flash_box(old, prev, frame)
            if box:
                candidates.append(dict(frame=middle, time=round(t, 6), box=box))
        old, prev = prev, frame
    if decoded < 3:
        raise ValueError('视频或所选时间段不足三帧，无法检测')
    return dict(fps=float(fps), decoded_frames=decoded, checked_frames=checked,
                scan_size=[prev.shape[1], prev.shape[0]], candidate_count=len(candidates),
                candidates=candidates, visual_acceptance='not_assessed',
                note='帧号从零开始，时间单位为秒。box 是检测图内的左、上、宽、高。请回看候选帧和相邻画面。')


def _frames(stream, w, h):
    while header := stream.readline(1024):
        raw = stream.read(w*h)
        if not header.startswith(b'FRAME') or len(raw) != w*h:
            raise ValueError('视频解码数据不完整')
        yield np.frombuffer(raw, np.uint8).reshape(h, w)


def scan(video, *, start=0, end=None, timeline=None, cuts=()):
    """Scan one local CFR MP4. Decode neighbouring handles around the interval."""
    video = Path(video).resolve()
    if video.suffix.lower() != '.mp4' or not video.is_file():
        raise ValueError('请选择本地 MP4 文件')
    if not math.isfinite(start) or start < 0 or (end is not None and
            (not math.isfinite(end) or end <= start)):
        raise ValueError('检测区间需满足 0 ≤ start < end')
    cuts = set(cuts)
    declared = None
    if timeline:
        data = json.loads(Path(timeline).read_text(encoding='utf-8'))
        data = data.get('props', data) if isinstance(data, dict) else None
        if not isinstance(data, dict) or not isinstance(data.get('shots'), list):
            raise ValueError('时间轴需包含 shots 数组')
        if 'sha256' in data and data['sha256'] != file_hash(video):
            raise ValueError('时间轴对应另一份视频，请使用同次导出生成的文件')
        declared = data.get('fps')
        credits = data.get('credits') or {}
        if not isinstance(credits, dict):
            raise ValueError('时间轴 credits 应为对象')
        cards = credits.get('cards', [])
        for item in data['shots'] + cards:
            cuts.add(item['first'])
    if any(type(f) is not int or f < 0 for f in cuts):
        raise ValueError('每个镜头首帧必须是非负整数')
    seek = max(0, math.floor(start) - 1)
    command = [ffmpeg(), '-nostdin', '-v', 'error', '-xerror', '-ss', str(seek),
               '-protocol_whitelist', 'file', '-f', 'mov', '-i', str(video), '-map', '0:V:0']
    if end is not None:
        command.extend(['-t', str(end - seek + 1)])
    command.extend(['-vf', 'scale=512:512:force_original_aspect_ratio=decrease',
                    '-fps_mode', 'passthrough', '-pix_fmt', 'gray', '-f', 'yuv4mpegpipe', '-'])
    # YUV4MPEG supplies dimensions and the rational frame rate in-band. Stderr
    # stays separate so a decoder warning cannot block a long streaming scan.
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=errors) as proc:
        header = proc.stdout.readline(1024).split()
        if not header or header[0] != b'YUV4MPEG2' or b'Cmono' not in header:
            raise ValueError('无法读取视频流或帧率')
        meta = {s[:1]: s[1:] for s in header[1:]}
        rate = Fraction(meta[b'F'].decode().replace(':', '/'))
        if declared is not None and not math.isclose(float(declared), float(rate), abs_tol=0.001):
            raise ValueError('时间轴和成片帧率不一致')
        result = scan_frames(_frames(proc.stdout, int(meta[b'W']), int(meta[b'H'])),
                             float(rate), first_frame=math.ceil(seek * rate),
                             cuts=cuts, start=start, end=end)
        if proc.wait():
            errors.seek(0)
            raise ValueError('视频解码失败 ' + errors.read(500).decode(errors='replace'))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='production.py city-flicker',
                                     description='逐帧标出恒定帧率 MP4 中需复看的单帧亮暗闪块')
    parser.add_argument('video', type=Path)
    parser.add_argument('--start', type=float, default=0, help='起始秒数，含')
    parser.add_argument('--end', type=float, help='结束秒数，不含')
    parser.add_argument('--cut', action='append', type=int, default=[], help='新镜头的首帧，从 0 起算，可重复')
    parser.add_argument('--timeline', type=Path, help='同版时间轴 JSON，读取 shots 和 credits.cards 的 first')
    parser.add_argument('--output', type=Path, help='另存为新的 JSON 文件')
    args = parser.parse_args(argv)
    try:
        result = scan(args.video, start=args.start, end=args.end,
                      timeline=args.timeline, cuts=args.cut)
        payload = json.dumps(result, indent=2, ensure_ascii=False)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open('x', encoding='utf-8') as dest:
                dest.write(payload+'\n')
        print(payload)
    except (KeyError, TypeError, ValueError, OSError, ZeroDivisionError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
