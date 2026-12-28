// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import test from 'node:test';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { withPictureCache, renderParts, checkPart, requireSpace } from '../../city-story/render-parts.mjs';

const stream = {
  codec_type: 'video', codec_name: 'h264', width: 1920, height: 1080, r_frame_rate: '24/1', nb_read_frames: '2',
};
function probe(streams = [stream], stderr = '') {
  return { RenderInternals: { callFf: async ({ bin, args }) => {
    assert.equal(bin, 'ffprobe');
    assert.ok(args.includes('-count_frames'));
    return { stdout: JSON.stringify({ streams }), stderr };
  } } };
}

async function fixture(t) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'vi-say-resume-'));
  t.after(() => fs.rm(dir, { recursive: true, force: true }));
  const dest = path.join(dir, 'v1');
  const saved = path.join(dir, '.city-render-v1', 'picture-0.mp4');
  const files = { 'city-edition.json': 'a', 'timeline.js': 'b', 'media/clip.mp4': 'c', 'media/view.glb': 'd' };
  await fs.mkdir(path.join(dir, 'media'));
  for (const name of Object.keys(files)) await fs.writeFile(path.join(dir, name), files[name]);
  const calls = [];
  const run = ({ stop, edit, renderer = probe() } = {}) => withPictureCache(dest, async (scratch, cache) => {
    const jobs = [0, 2].map((start, i) => ({
      output: path.join(scratch, 'picture-' + i + '.mp4'),
      frameRange: [start, start + 1], scale: 1.5, muted: true,
    }));
    edit?.(jobs[0]);
    await renderParts({ dir, jobs, files, cache, fps: 24, renderer }, async (_, entry, pending, options) => {
      assert.deepEqual(options.publicFiles, ['timeline.js', 'media/clip.mp4']);
      for (const job of pending) {
        const name = path.basename(job.output);
        calls.push(name);
        await fs.writeFile(job.output, name);
        if (stop === name) throw Error('interrupted');
        await options.onJobComplete(job);
      }
    });
    for (const job of jobs) assert.equal(await fs.readFile(job.output, 'utf8'), path.basename(job.output));
    if (stop === 'mux') throw Error('interrupted');
  });
  return { run, calls, files, dest, saved };
}

test('interruption keeps only committed parts, including when mux fails after the last part', async (t) => {
  const { run, calls, saved } = await fixture(t);
  await assert.rejects(run({ stop: 'picture-1.mp4' }), /interrupted/);
  await fs.access(saved);
  await assert.rejects(fs.access(path.join(path.dirname(saved), 'picture-1.mp4')), { code: 'ENOENT' });
  await assert.rejects(run({ stop: 'mux' }), /interrupted/);
  assert.deepEqual(calls, ['picture-0.mp4', 'picture-1.mp4', 'picture-1.mp4']);
  await run();
  assert.equal(calls.length, 3);
  await assert.rejects(fs.access(path.dirname(saved)), { code: 'ENOENT' });
});

test('matching names or matching frame counts alone cannot authorize reuse', async (t) => {
  const { run, calls, files, saved } = await fixture(t);
  const interrupted = (edit) => assert.rejects(run({ stop: 'mux', edit }), /interrupted/);
  await interrupted();
  await fs.writeFile(saved, 'picture-1.mp4'); // Same size and streams, wrong digest.
  await interrupted();
  await fs.writeFile(saved + '.json', '{');
  await interrupted();
  await interrupted((j) => { j.frameRange = [5, 6]; });
  await interrupted((j) => { j.frameRange = [5, 6]; j.scale = 2; });
  files['city-edition.json'] = 'new-seal';
  await run();
  assert.equal(calls.filter((s) => s === 'picture-0.mp4').length, 6);
  assert.equal(calls.filter((s) => s === 'picture-1.mp4').length, 2);
});

test('a broken, shortened, resized, audible or recoded part cannot be committed', async (t) => {
  const { run, saved } = await fixture(t);
  await assert.rejects(run({ renderer: probe([stream], 'decode failure') }), /画面分段/);
  await assert.rejects(fs.access(saved), { code: 'ENOENT' });
  for (const patch of [{ width: 1024 }, { r_frame_rate: '30/1' }, { nb_read_frames: '1' }, { codec_name: 'hevc' }]) {
    await assert.rejects(checkPart(probe([{ ...stream, ...patch }]), { frameRange: [2, 3], output: saved }, 24), /画面分段/);
  }
  await assert.rejects(checkPart(probe([stream, { codec_type: 'audio' }]), { output: saved }, 24), /画面分段/);
});

test('one exporter per version, no removal of existing user files', async (t) => {
  const { run, dest, saved } = await fixture(t);
  await withPictureCache(dest, async () => {
    await assert.rejects(run(), /请勿重复启动/);
  });
  await fs.mkdir(path.dirname(saved));
  await fs.writeFile(saved, 'foreign');
  await assert.rejects(run(), /拒绝覆盖/);
  assert.equal(await fs.readFile(saved, 'utf8'), 'foreign');
});

test('space preflight uses available blocks and reports both required and available storage', async () => {
  const statfs = async () => ({ bsize: 4096, bavail: 256, bfree: 100000 });
  await requireSpace('/example', 1024 * 1024, statfs);
  await assert.rejects(requireSpace('/example', 1024 * 1024 + 1, statfs), /空间不足.*2 MiB.*1 MiB/);
});
