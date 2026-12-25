// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import { createReadStream, constants } from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export async function digest(file) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest('hex');
}

export async function sealEdition(
  directory,
  require,
  composition = fileURLToPath(new URL('./review.jsx', import.meta.url)),
) {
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
  await fs.writeFile(path.join(directory, 'city-edition.json'), JSON.stringify({ lock, hashes }, null, 2));
}

export async function verifyEdition(directory) {
  const { hashes, lock } = JSON.parse(await fs.readFile(path.join(directory, 'city-edition.json'), 'utf8'));
  const required = ['index.html', 'player.js', 'timeline.js', 'city-composition.mjs', 'media/narration.wav'];
  if (!required.every((name) => hashes[name])) throw Error('本版渲染清单缺少播放器或时间轴');
  if ((await digest(fileURLToPath(new URL('../remotion/package-lock.json', import.meta.url)))) !== lock)
    throw Error('此版本使用不同的渲染依赖。请用原版运行环境导出，或重新生成版本核对。');
  for (const [name, expected] of Object.entries(hashes)) {
    const file = path.resolve(directory, name);
    if (
      !file.startsWith(directory + path.sep) ||
      path.relative(directory, file).split(path.sep).join('/') !== name ||
      (await digest(file)) !== expected
    )
      throw Error('版本文件已改变：' + name);
  }
  return path.join(directory, 'city-composition.mjs');
}

// The working preview may use shared media. Only immutable files for this edition
// belong in a portable copy. Do not dereference the entire city project.
export async function roamFiles(directory) {
  const seal = 'city-edition.json';
  const { hashes } = JSON.parse(await fs.readFile(path.join(directory, seal), 'utf8'));
  const manifest = 'delivery.json';
  const delivery = JSON.parse(await fs.readFile(path.join(directory, manifest), 'utf8'));
  const expected = { ...hashes, [seal]: await digest(path.join(directory, seal)) };
  const items = Object.values(delivery.artifacts);
  if (
    !delivery.city_roam ||
    delivery.profile !== 'html_preview' ||
    !['城市全景.html', '城市模型.glb', '运镜.json', 'media/street.glb.js', 'media/roam-view.js'].every(
      (k) => hashes[k],
    ) ||
    new Set(items.map((a) => a.path)).size !== Object.keys(expected).length ||
    !items.every((a) => Object.hasOwn(expected, a.path) && a.sha256 === expected[a.path])
  )
    throw Error('三维交付清单与已封存版本不一致');
  return { ...expected, [manifest]: await digest(path.join(directory, manifest)) };
}

export async function portableCopy(directory, out, files) {
  await fs.mkdir(out);
  for (const [name, expected] of Object.entries(files)) {
    const src = path.resolve(directory, name),
      dst = path.resolve(out, name);
    if (!dst.startsWith(out + path.sep) || !src.startsWith(directory + path.sep))
      throw Error('版本文件路径越界 ' + name);
    await fs.mkdir(path.dirname(dst), { recursive: true });
    await fs.copyFile(src, dst, constants.COPYFILE_EXCL | constants.COPYFILE_FICLONE);
    if ((await digest(dst)) !== expected) throw Error('三维文件复制前后不一致 ' + name);
  }
}
