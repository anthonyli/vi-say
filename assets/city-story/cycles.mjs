// SPDX-License-Identifier: Apache-2.0
// Reusable, scene-local cache. The offline viewer retains the original GLB.
import { createHash, randomUUID } from 'node:crypto';
import { createReadStream } from 'node:fs';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { cameraAt, clampPitch, eyeOf } from './roam-camera.mjs';
import { cacheBudget, checkSpace, runBlender } from './cycles-process.mjs';

const hash = (bytes) => createHash('sha256').update(bytes).digest('hex');
const renderer = fileURLToPath(new URL('../../scripts/city_cycles.py', import.meta.url));
const filename = (index) => String(index).padStart(6, '0');

async function fileHash(file) {
  const digest = createHash('sha256');
  for await (const chunk of createReadStream(file)) digest.update(chunk);
  return digest.digest('hex');
}

export function sampleIndices(shot) {
  const n = shot.last - shot.first;
  if (!Number.isInteger(n) || n < 1) throw Error('Cycles 要求非空的整帧区间');
  const marks = (shot.moves || []).map(({ frame }) => frame - shot.first);
  return [...new Set([0, Math.floor(n / 2), n - 1, ...marks])].sort((a, b) => a - b);
}

export function shotTrack(doc, shot) {
  if (!shot.model || shot.region || shot.role === 'match' || shot.poses?.length !== 2)
    throw Error('Cycles 需要独立场景和明确的起止机位');
  return Array.from({ length: shot.last - shot.first }, (_, i) => {
    const { pose } = cameraAt(doc, shot, shot.first + i);
    pose[4] = clampPitch(pose[4]);
    return [eyeOf(pose), pose.slice(0, 3)];
  });
}

// Blender writes a baseline JPEG. Check SOF dimensions as well as the digest
// so a thumbnail or partial encode with its own checksum cannot replace a frame.
function matchesFrame(data, width) {
  if (data.length < 4 || data.readUInt16BE(0) !== 0xffd8 ||
      data.readUInt16BE(data.length - 2) !== 0xffd9) return false;
  let sized = false;
  for (let pos = 2; pos + 4 < data.length;) {
    if (data[pos++] !== 0xff) return false;
    const marker = data[pos++];
    const len = data.readUInt16BE(pos);
    if (len < 2 || pos + len >= data.length - 2) return false;
    if (marker === 0xc0 || marker === 0xc2) {
      if (len < 8 || data.readUInt16BE(pos + 3) !== width * 9 / 16 ||
          data.readUInt16BE(pos + 5) !== width) return false;
      sized = true;
    }
    if (marker === 0xda) return sized;
    pos += len;
  }
  return false;
}

async function verified(root, index, width) {
  const base = path.join(root, filename(index));
  try {
    const bytes = await fs.readFile(base + '.jpg');
    if (!matchesFrame(bytes, width)) return null;
    if (hash(bytes) === (await fs.readFile(base + '.sha256', 'ascii'))) return bytes;
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
  }
  return null;
}

async function packedScene(file) {
  try {
    const expected = await fs.readFile(file + '.sha256', 'ascii');
    return expected === (await fileHash(file));
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
    return false;
  }
}

export async function renderShot(config, doc, shot, file, selection = null) {
  const { program, cache } = config;
  const job = {
    source: await fileHash(file),
    renderer: hash(await fs.readFile(renderer)),
    blender: (await fs.stat(program)).mtimeMs,
    fps: doc.fps,
    night: !!shot.night,
    settings: shot.cycles,
    track: shotTrack(doc, shot),
  };
  const text = JSON.stringify(job);
  const key = hash(text);
  const root = path.resolve(cache, key);
  await fs.mkdir(root, { recursive: true });
  await fs.writeFile(path.join(root, 'track.json'), text);
  const missing = [], samples = [];
  const width = shot.cycles?.width ?? 1920;
  const wanted = new Set(selection ?? job.track.keys());
  for (const index of wanted) {
    if (!Number.isInteger(index) || !job.track[index]) throw Error('Cycles 抽帧超出镜头范围');
    const bytes = await verified(root, index, width);
    if (bytes) samples.push(bytes.length);
    else missing.push(index);
  }
  // A lost packed scene can be rebuilt without rendering the JPEGs again.
  // An explicitly empty selection only computes the key and writes the track.
  const blend = path.join(root, 'scene.blend');
  const buildScene = wanted.size > 0 && !(await packedScene(blend));
  if (wanted.size) console.error(`Cycles ${shot.label} 复用 ${samples.length}/${wanted.size} 帧`);
  if (missing.length || buildScene) {
    const budget = (modelBytes = 0) => cacheBudget({
      width, samples, modelBytes, outstanding: wanted.size - samples.length,
    });
    await checkSpace(root, shot.label, budget(buildScene ? (await fs.stat(file)).size : 0), true);
    if (buildScene) {
      // Never trust a partial .blend from an interrupted save. Preserve
      // unsigned older projects, including possible manual edits, separately.
      try {
        await fs.rename(blend, path.join(root, 'unverified-' + randomUUID() + '.blend'));
      } catch (err) {
        if (err.code !== 'ENOENT') throw err;
      }
    }
    const start = Date.now();
    let lastReport = start, rendered = 0, sealScene = buildScene;
    async function progress(end, finished) {
      const previous = rendered;
      while (rendered < end) {
        const index = missing[rendered];
        const bytes = await verified(root, index, width);
        if (!bytes) {
          if (finished) throw Error(`Cycles ${shot.label} 第 ${index} 帧未完整写入，请原命令续跑`);
          break;
        }
        samples.push(bytes.length);
        rendered++;
      }
      // Python packs the scene before the first frame. Seal it as soon as
      // we have proof that save finished, even if the batch is interrupted later.
      if (sealScene && (rendered || finished)) {
        if ((await fs.stat(blend)).size < 1000) throw Error('Cycles 工程文件写入不完整');
        await fs.writeFile(blend + '.sha256', await fileHash(blend));
        sealScene = false;
      }
      const now = Date.now();
      const left = missing.length - rendered;
      if (finished || (!previous && rendered) || now - lastReport >= 30000) {
        lastReport = now;
        const estimate = rendered ? Math.ceil((now - start) * left / rendered / 1000) : null;
        const status = !left ? '完成' : estimate == null ? '准备首帧' : `本镜还需约 ${estimate} 秒`;
        console.error(`Cycles ${shot.label} ${samples.length}/${wanted.size} 帧，${status}`);
      }
      if (left) await checkSpace(root, shot.label, budget());
    }
    // A bounded batch also keeps the argument list short on Windows.
    // Run once even with zero frames when only the .blend needs repair.
    do {
      const frames = missing.slice(rendered, rendered + 120);
      const end = rendered + frames.length;
      await runBlender(
        program,
        [
          '--background', '--factory-startup', '--disable-autoexec',
          '--threads', '6', '--python-exit-code', '1', '--python', renderer,
          '--', root, path.resolve(file), ...frames.map(String),
        ],
        shot.label,
        (finished) => progress(end, finished),
      );
    } while (rendered < missing.length);
  }
  return {
    key,
    root,
    async frame(index) {
      const bytes = await verified(root, index, width);
      if (!bytes) throw Error('Cycles 帧缺失或内容已变更 ' + index);
      return bytes;
    },
  };
}
