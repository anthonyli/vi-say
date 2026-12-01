// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

export async function buildHtmlPreview(doc, assets, target, runtime, {
  recorded = false,
  compositionEntry = fileURLToPath(new URL('./src/preview-content.jsx', import.meta.url)),
} = {}) {
  const require = createRequire(path.join(runtime.dir, 'package.json'));
  const {build} = require('esbuild');
  const {audioReview, reviewBadgeVisible, audioFile, silentWindows, ...props} = doc;
  const html = await fs.readFile(new URL('./review-player.html', import.meta.url), 'utf8');
  await fs.mkdir(path.dirname(target), {recursive: true});
  await fs.mkdir(target);
  try {
    const media = path.join(target, 'media');
    await fs.mkdir(media);
    for (const [source, name] of assets) {
      const destination = path.resolve(media, name);
      if (!destination.startsWith(media + path.sep)) throw new Error('Preview media needs a path inside media/');
      await fs.mkdir(path.dirname(destination), {recursive: true});
      await fs.copyFile(source, destination);
    }
    await build({
      entryPoints: [fileURLToPath(new URL('./src/preview.jsx', import.meta.url))],
      alias: {'vi-say-preview-composition': path.resolve(compositionEntry)},
      outfile: path.join(target, 'player.js'),
      nodePaths: [runtime.nodeModules],
      bundle: true,
      minify: true,
      charset: 'utf8',
      target: 'chrome110',
    });
    await fs.writeFile(path.join(target, 'timeline.js'), `window.viSayPreview = ${JSON.stringify({props, recorded})};\n`);
    await fs.writeFile(path.join(target, 'index.html'), html);
  } catch (error) {
    await fs.rm(target, {recursive: true, force: true});
    throw error;
  }
  return path.join(target, 'index.html');
}
