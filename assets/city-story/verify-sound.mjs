// SPDX-License-Identifier: Apache-2.0
// Decode the actual mux, including its first syllable. Do not trust container duration alone.
const rate = 12000;
async function decode(renderer, file) {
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
      '-map',
      '0:a:0',
      '-vn',
      '-ac',
      '1',
      '-ar',
      String(rate),
      '-f',
      'wav',
      '-c:a',
      'pcm_s16le',
      'pipe:1',
    ],
  });
  const chunks = [];
  for await (const bytes of ff.stdout) chunks.push(bytes);
  await ff;
  const data = Buffer.concat(chunks);
  let pos = 12;
  while (pos + 8 <= data.length && data.toString('ascii', pos, pos + 4) !== 'data') {
    const size = data.readUInt32LE(pos + 4);
    pos += 8 + size + (size % 2);
  }
  if (pos + 8 >= data.length) throw Error('无法解码音轨');
  return new Int16Array(data.buffer, data.byteOffset + pos + 8, (data.length - pos - 8) / 2);
}

export function compareSound(reference, actual, props) {
  const end = Math.round(props.duration * rate);
  if (!actual.length || Math.abs(actual.length - end) > rate * (0.08 + 1 / props.fps))
    throw Error('MP4 音轨与时间轴长度不符');
  const first = props.captions[0],
    last = props.captions.at(-1);
  if (!reference.length || reference.length < Math.round((last.end - 0.01) * rate))
    throw Error('终混未覆盖全部口播');
  const windows = [];
  let lowest = 1;
  for (let i = 0; i < Math.min(reference.length, end); i += rate / 4) {
    let a = 0,
      b = 0,
      ab = 0;
    for (let j = i; j < Math.min(i + rate / 4, reference.length, end); j++) {
      const x = reference[j],
        y = actual[j] || 0;
      a += x * x;
      b += y * y;
      ab += x * y;
    }
    if (a < (rate / 4) * 30 ** 2) {
      if (b > (rate / 4) * 180 ** 2) throw Error('MP4 多出声音 ' + i / rate + ' 秒');
      continue;
    }
    const similarity = ab / Math.sqrt(a * b || 1);
    if (similarity < 0.9 || b / a < 0.55 || b / a > 1.7)
      throw Error('MP4 与本版终混不同步或缺音 ' + i / rate + ' 秒');
    lowest = Math.min(lowest, similarity);
    windows.push(i / rate);
  }
  // Legacy silent layout tests are not narrated episodes.
  if (!windows.length && !props.roam && !props.world && props.scope !== 'full') return { silent: true };
  // A matched quarter-second interval covers its entire span. For a short
  // final interval, never count padding beyond the two decoded waveforms.
  const matchedEnd = Math.min(
    (windows.at(-1) ?? -1) + 0.25,
    Math.min(reference.length, actual.length, end) / rate,
  );
  if (!windows.length || windows[0] > first.start + 0.25 || matchedEnd < last.end - 0.65)
    throw Error('请检查首句与末句，终混缺少有效信号');
  return { windows: windows.length, lowest, seconds: actual.length / rate };
}

export async function verifySound(renderer, source, file, props) {
  return compareSound(await decode(renderer, source), await decode(renderer, file), props);
}
