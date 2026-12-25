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
  await page.evaluate(() => {
    window.cityVideoSources = new Set();
    new MutationObserver(() => {
      for (const video of document.querySelectorAll('video')) window.cityVideoSources.add(video.src);
    }).observe(document.body, { subtree: true, childList: true, attributeFilter: ['src'] });
  });
  assert.deepEqual(await page.evaluate(checkCityPictures), []);
  const missingFlights = await page.evaluate(() => {
    const stops = window.viSayPreview.props.routeStops;
    return [...window.cityVideoSources]
      .filter(url => stops.some((stop, i) => stop.stableRoute && url.includes('/hop-' + i + '.mp4')));
  });
  assert.deepEqual(missingFlights, [], '平移路线不应加载未生成的飞行影片');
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
    // The new scene can paint before the audio element finishes an asynchronous seek.
    const end=performance.now()+2000;
    do {
      const audio = [...document.querySelectorAll('audio')].find((a) =>
        a.currentSrc.includes('narration.wav'),
      );
      if (audio?.error) throw Error(audio.error.message);
      if (audio?.readyState>=2&&!audio.seeking) return labels;
      await new Promise(requestAnimationFrame);
    } while(performance.now()<end);
    throw Error('解压后的旁白未成功加载');
  });
  assert.deepEqual(visited, ['古桥', '钟楼']);
  if (process.argv.includes('--street')) {
    const locator = await page.evaluate(() => ({
      districts: [...document.querySelectorAll('[data-route-district]')].map(el => el.dataset.routeDistrict),
      tinted: !!document.querySelector('[data-route-tint]'),
      title: document.querySelector('[data-route-endpoints]')?.textContent,
    }));
    assert.deepEqual(locator.districts, ['本城']);
    assert.equal(locator.tinted, true);
    assert.match(locator.title, /BELL TOWER/);
  }
} finally {
  await browser.close({ silent: true });
}
