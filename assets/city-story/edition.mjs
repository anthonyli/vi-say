// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import { createReadStream } from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

async function digest(file) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest('hex');
}

export async function sealEdition(directory, require, composition = fileURLToPath(new URL('./review.jsx', import.meta.url))) {
  // Bundle local JSX, palette, effects and map code now. External rendering
  // dependencies use the lockfile shared by this edition's preview and export.
  await require('esbuild').build({
    entryPoints: [composition],
    bundle: true,
    format: 'esm',
    packages: 'external',
    outfile: path.join(directory, 'city-composition.mjs'),
    charset: 'utf8',
  });
  const files = ['index.html', 'timeline.js', 'player.js', 'city-composition.mjs'];
  for (const name of await fs.readdir(path.join(directory, 'media'))) files.push('media/' + name);
  const hashes = {};
  for (const name of files) hashes[name] = await digest(path.join(directory, name));
  const lock = await digest(fileURLToPath(new URL('../remotion/package-lock.json', import.meta.url)));
  await fs.writeFile(
    path.join(directory, 'city-edition.json'),
    JSON.stringify({ lock, hashes }, null, 2),
  );
}

export async function verifyEdition(directory) {
  const { hashes, lock } = JSON.parse(
    await fs.readFile(path.join(directory, 'city-edition.json'), 'utf8'),
  );
  const required = [
    'index.html',
    'player.js',
    'timeline.js',
    'city-composition.mjs',
    'media/narration.wav',
  ];
  if (!required.every((name) => hashes[name])) throw Error('本版渲染清单缺少播放器或时间轴');
  if ((await digest(fileURLToPath(new URL('../remotion/package-lock.json', import.meta.url)))) !== lock)
    throw Error('此版本使用不同的渲染依赖。请用原版运行环境导出，或重新生成版本核对。');
  for (const [name, expected] of Object.entries(hashes)) {
    const file = path.resolve(directory, name);
    if (!file.startsWith(directory + path.sep) || (await digest(file)) !== expected)
      throw Error('版本文件已改变：' + name);
  }
  return path.join(directory, 'city-composition.mjs');
}
