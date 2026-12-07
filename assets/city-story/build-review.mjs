// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {buildHtmlPreview} from '../remotion/html-preview.mjs';
import {prepareRuntime} from '../remotion/runtime.mjs';
import {sealEdition} from './edition.mjs';
import {buildRoute} from './build-route.mjs';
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
const previewUrl = pathToFileURL(preview).href;
const require = createRequire(path.join(dir, 'package.json'));
const {openBrowser} = require('@remotion/renderer');
// Remotion resolves its browser cache relative to the working directory.
process.chdir(dir);
const browser = await openBrowser('chrome', {chromiumOptions:{gl:process.platform==='darwin'?'angle':'swangle'},browserExecutable: process.env.REMOTION_BROWSER_EXECUTABLE});
try {
  if (model) await buildRoute(model, path.resolve(target), require, browser, doc.map.series.at(-1).name);
  const page = await browser.newPage({context: () => null, logLevel: 'error', indent: false,
    pageIndex: 0, onBrowserLog: null, onLog: () => {}});
  const failures = new Set();
  for (const [width, height] of [[1280, 900], [390, 844]]) {
    await page.setViewport({width, height, deviceScaleFactor: 1});
    await page.goto({url: previewUrl, timeout: 30000});
    for (const inspect of [measureCityCaptions, checkCityEndingAndReveals, ...(width===1280?[checkCityPictures]:[])]) {
      for (const issue of await page.evaluate(inspect)) failures.add(issue);
    }
  }
  if (failures.size) throw new Error('请核对字幕安全区、分步画面和片尾：\n' + [...failures].join('\n'));
} finally {
  await browser.close({silent: true});
}

await sealEdition(path.resolve(target), require);
