// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { renderShot } from '../../city-story/cycles.mjs';
import { cacheBudget, checkSpace, runBlender } from '../../city-story/cycles-process.mjs';

const digest = (data) => createHash('sha256').update(data).digest('hex');

test('Cycles budgets only remaining frames and adapts to measured sample size', async () => {
  const job = { width: 1920, samples: [], outstanding: 72 };
  const initial = cacheBudget(job);
  const measured = cacheBudget({ ...job, samples: [200000, 350000] });
  assert.ok(measured < initial);
  assert.ok(cacheBudget({ ...job, outstanding: 3 }) < initial);
  assert.ok(cacheBudget({ ...job, width: 3840 }) > initial);
  assert.ok(cacheBudget({ ...job, modelBytes: 8000000 }) > initial);
  assert.equal(cacheBudget({ ...job, outstanding: 0 }), 512 * 1024 ** 2);
  await assert.rejects(checkSpace(os.tmpdir(), '远景', Number.MAX_SAFE_INTEGER), /空间不足.*远景.*续跑/);
});

test('Cycles keeps a bounded diagnostic tail, handles process failure, and checks completed output', async () => {
  const args = ['-e', "process.stdout.write('x'.repeat(17 * 1024 ** 2))"];
  let finished = false;
  await runBlender(process.execPath, args, '楼', async (done) => { finished = done; });
  assert.equal(finished, true);
  await assert.rejects(runBlender(process.execPath, ['-e', 'console.error("end");process.exitCode=1'],
    '楼', async () => {}), /楼.*续跑.*\nend/);
  await assert.rejects(runBlender(process.execPath, ['-e', ''], '楼', async () => {
    throw Error('帧缺失');
  }), /帧缺失/);
});

// Stub the renderer at its file boundary. Real Blender/Pillow round-trips
// are covered by test_cycles_sample_command_uses_real_blender_and_repairs_damaged_frame.
test('Cycles resumes only signed, correctly sized frames and repairs a broken scene separately',
  { skip: process.platform === 'win32' }, async (t) => {
    const cache = await fs.mkdtemp(path.join(os.tmpdir(), 'city-frames-'));
    t.after(() => fs.rm(cache, { recursive: true, force: true }));
    const file = path.join(cache, 'model.glb');
    const program = path.join(cache, 'renderer');
    const shot = {
      model: 'model.glb', label: '城墙', first: 0, last: 3,
      poses: [[1, 1, 0, 0, .1, 8], [1, 1, 0, .4, .2, 7]],
      cycles: { width: 320 },
    };
    await fs.writeFile(file, 'geometry');
    await fs.writeFile(program, `#!/usr/bin/env node
const fs = require('node:fs');
const [root, file, ...frames] = process.argv.slice(process.argv.indexOf('--') + 1);
process.chdir(root);
fs.appendFileSync('calls', JSON.stringify(frames.map(Number)) + '\\n');
if (!fs.existsSync('scene.blend')) fs.writeFileSync('scene.blend', Buffer.alloc(1024, 1));
for (const i of frames) {
  const base = String(i).padStart(6, '0');
  // SOI, 320x180 SOF, SOS, test payload, EOI.
  const bytes = Buffer.from('ffd8ffc0000b0800b4014001011100ffda0008010100003f00aaffd9','hex');
  fs.writeFileSync(base+'.jpg', bytes);
  fs.writeFileSync(base+'.sha256', require('node:crypto').createHash('sha256').update(bytes).digest('hex'));
  if (fs.existsSync('interrupt')) process.exit(1);
}
`, { mode: 0o700 });
    const render = (selection) => renderShot({ cache, program }, { fps: 24 }, shot, file, selection);
    const { root } = await render([]);
    const local = (name) => path.join(root, name);
    const calls = async () => (await fs.readFile(local('calls'), 'utf8')).trim().split('\n').map(JSON.parse);
    await fs.writeFile(local('interrupt'), '');
    await assert.rejects(render(), /续跑/);
    await fs.unlink(local('interrupt'));
    const result = await render();
    await render();
    assert.deepEqual(await calls(), [[0, 1, 2], [1, 2]]);
    const frame = await result.frame(1);
    frame.writeUInt16BE(640, 9);
    await fs.writeFile(local('000001.jpg'), frame);
    await fs.writeFile(local('000001.sha256'), digest(frame));
    await fs.writeFile(local('000002.sha256'), 'wrong');
    await assert.rejects(result.frame(1), /已变更/);
    await render();
    assert.deepEqual((await calls()).at(-1), [1, 2]);
    await fs.writeFile(local('scene.blend'), Buffer.alloc(1024, 2));
    await render();
    assert.deepEqual((await calls()).at(-1), []);
    assert.equal(await fs.readFile(local('scene.blend.sha256'), 'ascii'), digest(Buffer.alloc(1024, 1)));
    assert.equal((await calls()).length, 4);
    assert.notEqual((await renderShot({ cache, program }, { fps: 30 }, shot, file, [])).key, result.key);
  });

test('Cycles stops a live worker when remaining disk space would be insufficient', async () => {
  await assert.rejects(runBlender(process.execPath, ['-e', 'setTimeout(() => {}, 12000)'], '主城',
    async (finished) => {
      assert.equal(finished, false);
      await checkSpace(os.tmpdir(), '主城', Number.MAX_SAFE_INTEGER);
    }), /空间不足.*主城/);
});
