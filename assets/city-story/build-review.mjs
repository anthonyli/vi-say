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
if (doc.alignedCharacters) {
  const segmenter = new Intl.Segmenter('zh', {granularity: 'word'});
  const timings = doc.alignedCharacters;
  let position = 0;
  for (const cue of doc.captions) {
    const words = [];
    let leading = '';
    for (const {segment} of segmenter.segment(cue.text)) {
      const letters = Array.from(segment.toLowerCase()).filter(c => /[\p{L}\p{N}]/u.test(c));
      if (!letters.length) {
        if (words.length) words[words.length - 1].text += segment;
        else leading += segment;
        continue;
      }
      const at = timings[position]?.start;
      for (const letter of letters) {
        if (timings[position++]?.char !== letter) throw new Error('字幕与对齐字表不一致：' + cue.text);
      }
      words.push({at: Math.max(cue.start, Math.min(at, cue.end - 1 / doc.fps)), text: leading + segment});
      leading = '';
    }
    cue.spokenWords = words;
  }
  if (position !== timings.length) throw new Error('字幕未覆盖完整对齐字表');
  delete doc.alignedCharacters;
}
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
