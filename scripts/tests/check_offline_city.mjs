// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { loadRuntime } from '../../assets/remotion/runtime.mjs';
import { checkCityPictures } from '../../assets/city-story/measure-captions.mjs';

const url = pathToFileURL(process.argv[2]).href;
const { dir, renderer } = await loadRuntime();
process.chdir(dir);
const browser = await renderer.openBrowser('chrome', {
  browserExecutable: process.env.REMOTION_BROWSER_EXECUTABLE,
});
try {
  const page = await browser.newPage({
    context: () => null,
    logLevel: 'error',
    indent: false,
    pageIndex: 0,
    onBrowserLog: null,
    onLog: () => {},
  });
  await page.goto({ url, timeout: 30000 });
  assert.deepEqual(await page.evaluate(checkCityPictures), []);
  const visited = await page.evaluate(async () => {
    const buttons = [...document.querySelectorAll('nav[aria-label="城内地点"] button')];
    const labels = [];
    for (const button of buttons) {
      button.click();
      for (let frame = 0; frame < 100; frame++) {
        await new Promise(requestAnimationFrame);
        if (document.querySelector('[data-stop]')?.dataset.stop === button.textContent) {
          labels.push(button.textContent);
          break;
        }
      }
    }
    const audio = [...document.querySelectorAll('audio')].find((a) =>
      a.currentSrc.includes('narration.wav'),
    );
    if (!audio || audio.error || audio.readyState < 2) throw Error('解压后的旁白未成功加载');
    return labels;
  });
  assert.deepEqual(visited, ['古桥', '钟楼']);
} finally {
  await browser.close({ silent: true });
}
