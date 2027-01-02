// SPDX-License-Identifier: Apache-2.0
// Interactive first look. Reuse the real street exporter and camera/viewer,
// without copying audio, baking a movie, or reserving a numbered edition.
import fs from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { prepareRuntime } from '../remotion/runtime.mjs';
import { buildRoute } from './build-route.mjs';
import { checkTour } from './check-roam.mjs';

const [input, output] = process.argv.slice(2);
const target = path.resolve(output);
const { doc, assets, model, geometryOnly = false } = JSON.parse(await fs.readFile(input, 'utf8'));
if (!doc.roam?.tourPreview || !model.roam) throw Error('请使用三维漫游计划');
const stage = await fs.mkdtemp(path.join(path.dirname(target), 'interactive-'));
const media = path.join(stage, 'media');
await fs.mkdir(media);
const { map, shots, fps, routeStops, roam } = doc;
const props = { map, shots, fps, routeStops, roam };
if (!geometryOnly)
  await fs.writeFile(path.join(stage, 'timeline.js'), 'window.viSayPreview=' + JSON.stringify({ props }) + ';');
const required = new Set([
  model.cityAsset || 'terrain-texture',
  ...(model.streetModels || []).map((s) => s.file),
  ...(geometryOnly ? [] : shots.filter((s) => s.model && s.model !== 'street.glb' && !s.region).map((s) => s.model)),
]);
for (const [source, name] of assets) {
  if (!required.has(name)) continue;
  if (path.basename(name) !== name) throw Error('试逛素材路径异常');
  await fs.copyFile(source, path.join(media, name), fs.constants.COPYFILE_FICLONE);
  required.delete(name);
}
if (required.size) throw Error('试逛素材缺失 ' + [...required].join('、'));

const { dir } = await prepareRuntime();
const require = createRequire(path.join(dir, 'package.json'));
const { openBrowser } = require('@remotion/renderer');
process.chdir(dir);
const browser = await openBrowser('chrome', {
  chromiumOptions: { gl: process.platform === 'darwin' ? 'angle' : 'swangle' },
  browserExecutable: process.env.REMOTION_BROWSER_EXECUTABLE,
});
async function createViewer() {
  await fs.mkdir(path.join(target, 'media'));
  for (const file of await fs.readdir(media)) {
    if (file === 'roam-view.js' || file.endsWith('.glb.js'))
      await fs.rename(path.join(media, file), path.join(target, 'media', file));
  }
  for (const file of ['三维库许可.txt', 'timeline.js'])
    await fs.rename(path.join(stage, file), path.join(target, file));
  const viewer = path.join(target, 'index.html');
  await fs.rename(path.join(stage, '城市全景.html'), viewer);
  const page = await browser.newPage({
    context: () => null, logLevel: 'error', indent: false, pageIndex: 0, onBrowserLog: null, onLog: () => {},
  });
  for (const [width, height] of [[1280, 900], [390, 844]]) {
    await page.setViewport({ width, height, deviceScaleFactor: 1 });
    await page.goto({ url: pathToFileURL(viewer).href, timeout: 60000 });
    const issues = await page.evaluate(checkTour);
    if (issues.length) throw Error(issues.join('\n'));
  }
}
try {
  await buildRoute(model, stage, require, browser, map.series.at(-1).name, props, undefined, {geometryOnly});
  await fs.mkdir(target);
  if (geometryOnly) {
    await fs.rename(path.join(stage, '城市模型.glb'), path.join(target, 'street.glb'));
  } else await createViewer();
} finally {
  await browser.close({ silent: true });
}
