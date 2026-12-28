// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {buildHtmlPreview} from '../remotion/html-preview.mjs';
import {prepareRuntime} from '../remotion/runtime.mjs';
import {sealEdition} from './edition.mjs';
import {buildRoute} from './build-route.mjs';
import {renderShot} from './cycles.mjs';
import {checkTour} from './check-roam.mjs';
import {bakeTransitions} from './bake-transitions.mjs';
import {checkCityEndingAndReveals, checkCityPictures, measureCityCaptions} from './measure-captions.mjs';

const [input, destination] = process.argv.slice(2);
const target = path.resolve(destination);
const {doc, assets, model} = JSON.parse(await readFile(input, 'utf8'));
const {dir} = await prepareRuntime();
const preview = await buildHtmlPreview(doc, assets, target, {dir, nodeModules: path.join(dir, 'node_modules')}, {
  compositionEntry: fileURLToPath(new URL('./review.jsx', import.meta.url)),
});
await bakeTransitions(doc, target);
// Finish long CPU jobs before launching the browser or loading the street GLB.
const rendered = new Map();
for (const shot of doc.shots) {
  if (!shot.cycles) continue;
  const config = {program: process.env.VISAY_BLENDER, cache: process.env.VISAY_CYCLES_CACHE};
  rendered.set(shot.file, await renderShot(config, doc, shot, path.join(target,'media',shot.model)));
}
const previewUrl = pathToFileURL(preview).href;
const require = createRequire(path.join(dir, 'package.json'));
const {openBrowser} = require('@remotion/renderer');
// Remotion resolves its browser cache relative to the working directory.
process.chdir(dir);
const browser = await openBrowser('chrome', {chromiumOptions:{gl:process.platform==='darwin'?'angle':'swangle'},browserExecutable: process.env.REMOTION_BROWSER_EXECUTABLE});
try {
  if (model) await buildRoute(model, path.resolve(target), require, browser, doc.map.series.at(-1).name, doc, rendered);
  const page = await browser.newPage({context: () => null, logLevel: 'error', indent: false,
    pageIndex: 0, onBrowserLog: null, onLog: () => {}});
  const failures = new Set();
  for (const [width, height] of [[1280, 900], [390, 844]]) {
    await page.setViewport({width, height, deviceScaleFactor: 1});
    await page.goto({url: previewUrl, timeout: 30000});
    for (const inspect of [measureCityCaptions, checkCityEndingAndReveals, ...(width===1280?[checkCityPictures]:[])]) {
      for (const issue of await page.evaluate(inspect)) failures.add(issue);
    }
    if (doc.roam) {
      await page.goto({url: pathToFileURL(path.join(target, '城市全景.html')).href, timeout: 30000});
      for (const issue of await page.evaluate(checkTour)) failures.add(issue);
      const back = await page.evaluate(() => document.querySelector('#back').href);
      await page.goto({url: back, timeout: 30000});
      const expected = Number(new URL(back).hash.replace('#frame-', ''));
      const returned = await page.evaluate(async (frame) => {
        const until = performance.now() + 5000;
        do {
          await new Promise(requestAnimationFrame);
          const seek = document.querySelector('input[aria-label="进度"]');
          if (seek && +seek.value === frame && location.hash === '#route-0') return true;
        } while (performance.now() < until);
        return false;
      }, expected);
      if (!returned) failures.add('从三维漫游返回时影片进度不符');
    }
  }
  if (failures.size) throw new Error('请核对字幕安全区、分步画面和片尾：\n' + [...failures].join('\n'));
} finally {
  await browser.close({silent: true});
}

await sealEdition(path.resolve(target), require);
