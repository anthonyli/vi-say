// SPDX-License-Identifier: Apache-2.0
import path from 'node:path';

const SIZE = 112 * 64;
export function checkStreams(streams, props) {
  const picture = streams.filter((s) => s.codec_type === 'video');
  const sound = streams.filter((s) => s.codec_type === 'audio');
  if (picture.length !== 1 || sound.length !== 1) throw Error('成片必须包含一路画面与一路终混');
  const video = picture[0],
    audio = sound[0];
  const [num, den] = video.r_frame_rate.split('/').map(Number);
  const seconds = Math.ceil(props.duration * props.fps) / props.fps;
  if (
    video.width !== 1920 ||
    video.height !== 1080 ||
    num / den !== props.fps ||
    !(Math.abs(Number(video.duration) - seconds) < 0.51 / props.fps)
  )
    throw Error('正片分辨率、帧率或时长与预览不一致');
  // Decoding audio alone would discard a late start specified by the container.
  const lag = Number(audio.start_time) - Number(video.start_time);
  if (!(Math.abs(lag) < 0.02 && Math.abs(Number(video.start_time)) < 0.02))
    throw Error('正片音画起点偏移，请核对开场');
  return { width: video.width, height: video.height, fps: num / den, lag };
}
export function isFlash(a, b, c, moving = false) {
  let left = 0,
    right = 0,
    across = 0,
    xSum = 0,
    ySum = 0,
    sum = 0,
    large = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i] - b[i],
      y = c[i] - b[i];
    left += Math.abs(x);
    right += Math.abs(y);
    across += Math.abs(x - y);
    xSum += x;
    ySum += y;
    if (x * y <= 0) continue;
    const delta = Math.min(Math.abs(x), Math.abs(y));
    sum += delta;
    if (delta > 25) large++;
  }
  if (sum / a.length <= 4 || large / a.length <= 0.06) return false;
  if (!moving) return true;
  // A light pulse reverses the mean in both directions. An A-B-A echo
  // returns to the preceding frame even if its mean stays the same.
  const pulse = xSum * ySum > 0 && Math.min(Math.abs(xSum), Math.abs(ySum)) > 4 * a.length;
  const echo = across < 0.78 * Math.min(left, right);
  return pulse || echo;
}
async function gray(renderer, file, route, visit) {
  // Ignore the subtitle band and (for route footage) the left-hand text area.
  const filter = (route ? 'crop=iw*.644:ih*.673:iw*.315:ih*.101,' : '') + 'scale=112:64:flags=area';
  const ff = renderer.RenderInternals.callFf({
    bin: 'ffmpeg',
    indent: false,
    logLevel: 'error',
    binariesDirectory: null,
    options: { buffer: false, encoding: null },
    args: [
      '-v',
      'error',
      '-xerror',
      '-i',
      file,
      '-vf',
      filter,
      '-an',
      '-pix_fmt',
      'gray',
      '-c:v',
      'rawvideo',
      '-f',
      'image2pipe',
      'pipe:1',
    ],
  });
  let count = 0,
    rest = Buffer.alloc(0);
  for await (const chunk of ff.stdout) {
    const data = Buffer.concat([rest, chunk]);
    let pos = 0;
    while (pos + SIZE <= data.length) {
      visit(data.subarray(pos, pos + SIZE), count++);
      pos += SIZE;
    }
    rest = data.subarray(pos);
  }
  await ff;
  if (rest.length || count === 0) throw Error('视频未解码到完整画面 ' + path.basename(file));
  return count;
}
function delta(a, b) {
  let diff = 0;
  for (let i = 0; i < SIZE; i++) diff += Math.abs(a[i] - b[i]);
  return diff / SIZE;
}
export async function verifyMotion(file, props, renderer, dir) {
  const streams = await renderer.RenderInternals.callFf({
    bin: 'ffprobe',
    indent: false,
    logLevel: 'error',
    binariesDirectory: null,
    args: [
      '-v',
      'error',
      '-show_entries',
      'stream=codec_type,width,height,r_frame_rate,start_time,duration',
      '-of',
      'json',
      file,
    ],
  });
  const format = checkStreams(JSON.parse(streams.stdout).streams, props);
  const { fps, shots } = props;
  const media = path.join(dir, 'media');
  const route = !!props.routeStops?.length;
  const references = new Map();
  // Load only actual 3D layers, never a still or the standalone tour.
  const sources = props.roam
    ? shots.filter((s) => s.roam)
    : props.world && props.backup
      ? [{ file: props.backup, first: 0, last: Math.ceil(props.credits.start * fps) }]
      : [];
  for (const shot of sources) {
    if (path.basename(shot.file) !== shot.file) throw Error('三维镜头文件名无效');
    const span = shot.last - shot.first;
    const expected = shot.sourceFrames ?? span;
    if (!Number.isSafeInteger(span) || span <= 0 || !Number.isSafeInteger(expected) || expected <= 0)
      throw Error('预览三维镜头帧数无效 ' + shot.file);
    const frames = [];
    const n = await gray(renderer, path.join(media, shot.file), true, (pixels) => {
      frames.push(Buffer.from(pixels));
    });
    if (n !== expected) throw Error('预览三维镜头帧数不匹配 ' + shot.file);
    // OffthreadVideo samples the frame covering local time j * playbackRate / fps.
    // Multiply before dividing to keep exact frame boundaries on the new timeline.
    for (let j = 0; j < span; j++) {
      references.set(shot.first + j, frames[Math.floor((j * n) / span)]);
    }
  }
  const windows = shots.flatMap((shot, i) => {
    if (shot.roam || shot.model) return [[shot.start, shot.end, true]];
    if (!i || shot.kind !== 'image') return [];
    const stop = props.routeStops?.find((s) => s.start === shot.start);
    if (!stop && shots[i - 1].kind !== 'image') return [];
    const at = shot.start + (stop?.flightSeconds ?? 0);
    return [[at, Math.min(shot.end, at + 1), false]];
  });
  let a,
    b,
    compared = 0,
    worst = 0;
  const flashes = [],
    mismatch = [];
  const frames = await gray(renderer, file, route, (c, k) => {
    const t = (k - 1) / fps;
    const window = windows.find(([start, end]) => t >= start && t < end);
    if (a && window && isFlash(a, b, c, window[2])) flashes.push(t.toFixed(3));
    const source = references.get(k);
    if (source) {
      const error = delta(source, c);
      compared++;
      worst = Math.max(error, worst);
      if (error > 12) mismatch.push(k);
    }
    a = b;
    b = c;
  });
  if (frames !== Math.ceil(props.duration * fps) || compared !== references.size)
    throw Error('整片帧数不匹配');
  if (mismatch.length) throw Error('正片与审定的三维镜头不符，帧 ' + mismatch.slice(0, 10).join('、'));
  if (flashes.length) throw Error('画面明暗反转，须复核（秒） ' + flashes.slice(0, 20).join('、'));
  return { frames, compared, worst, format };
}
