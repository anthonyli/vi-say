// SPDX-License-Identifier: Apache-2.0
import { spawn } from 'node:child_process';
import { statfs } from 'node:fs/promises';
import { setInterval } from 'node:timers/promises';

const MiB = 1024 * 1024;
const reserve = 512 * MiB;
const mb = (bytes) => Math.ceil(bytes / MiB) + ' MiB';

// Estimate only this shot's outstanding writes, on the cache volume. A proof
// run uses the number of requested samples, never the entire camera track.
export function cacheBudget({ width, outstanding, samples, modelBytes = 0 }) {
  const average = samples.length
    ? samples.reduce((a, b) => a + b, 0) / samples.length
    : width * (width * 9 / 16) * 0.5;
  const jpeg = Math.ceil(average * 1.25) + 8192; // variable detail, sidecar, block rounding
  return reserve + Math.ceil(1.5 * modelBytes) + outstanding * jpeg;
}

export async function checkSpace(root, label, budget, announce = false) {
  const { bavail, bsize } = await statfs(root);
  const free = bavail * bsize;
  const summary = `本镜预计需 ${mb(budget)}（含 ${mb(reserve)} 余量），可用 ${mb(free)}`;
  if (free < budget)
    throw Error(`Cycles 空间不足，${label} ${summary}。请释放缓存所在磁盘空间后原命令续跑。\n${root}`);
  if (announce) console.error(`Cycles ${label} ${summary}`);
}

// Avoid buffering hours of Blender logs. Observe signed JPEGs rather than
// parsing Blender's locale- and version-dependent progress output.
export async function runBlender(program, args, label, progress) {
  const child = spawn(program, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  let tail = '';
  const append = (chunk) => { tail = (tail + chunk).slice(-2000); };
  child.stdout.setEncoding('utf8').on('data', append);
  child.stderr.setEncoding('utf8').on('data', append);
  const timer = new AbortController();
  let failure;
  const closed = new Promise((resolve) => {
    child.once('error', (err) => { failure = err; });
    child.once('close', (code, signal) => {
      if (code !== 0) failure ??= Error(signal || 'exit ' + code);
      timer.abort();
      resolve();
    });
  });
  try {
    for await (const _ of setInterval(3000, null, { signal: timer.signal })) await progress(false);
  } catch (err) {
    if (err.name !== 'AbortError') {
      child.kill('SIGKILL');
      await closed;
      throw err;
    }
  }
  await closed;
  if (failure)
    throw Error(`Blender 渲染失败 ${label}，修复后原命令续跑，校验通过的帧会复用。\n${tail || failure.message}`,
      { cause: failure });
  await progress(true);
}
