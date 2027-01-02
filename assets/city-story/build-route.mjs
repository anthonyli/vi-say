// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {bakeRoam} from './bake-roam.mjs';
export async function buildRoute(model, target, require, browser, city, doc, rendered, {geometryOnly=false}={}) {
  if (geometryOnly && (!model.roam || model.cityAsset))
    throw Error('单独生成街区模型需要程序生成的三维路线');
  const media = path.join(target, 'media');
  // file:// WebGL textures require a same-origin data URL. Keep it separate
  // from geometry so a route-only edit reuses the same texture blob.
  const textureFile = path.join(media, 'terrain-texture');
  if(model.roam && model.cityAsset) {
    const page=await browser.newPage({context:()=>null,logLevel:'error',indent:false,pageIndex:0,onBrowserLog:null,onLog:()=>{}});
    try {await bakeRoam(target,doc,require,page,model.cityAsset,rendered)}
    finally {await page.close()}
    return;
  }
  const texture = await fs.readFile(textureFile);
  const mime = texture[0] === 0x89 ? 'image/png' : texture[0] === 0xff ? 'image/jpeg' : null;
  if (!mime) throw Error('三维底图需要 PNG 或 JPEG');
  await fs.writeFile(
    path.join(media, 'texture.js'),
    'window.cityTexture="data:' + mime + ';base64,' + texture.toString('base64') + '";',
  );
  await fs.unlink(textureFile);
  const template = await fs.readFile(new URL('./panorama.html', import.meta.url), 'utf8');
  const escape = (s) =>
    s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
  const viewer = path.join(target, '城市全景.html');
  await fs.writeFile(
    viewer,
    template
      .replaceAll('{{CITY}}', () => escape(city))
      .replace('{{CREDIT}}', () => escape(model.attribution)),
  );
  await fs.writeFile(
    path.join(media, 'model-data.js'),
    'window.cityModel = ' + JSON.stringify(model) + ';',
  );
  await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('./route-model.js', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    outfile: path.join(media, 'panorama.js'),
    bundle: true,
    minify: true,
  });
  const page = await browser.newPage({
    context: () => null,
    logLevel: 'error',
    indent: false,
    pageIndex: 0,
    onBrowserLog: null,
    onLog: () => {},
  });
  const scratch = await fs.mkdtemp(path.join(path.dirname(target), '.city-frames-'));
  try {
    await page.goto({ url: pathToFileURL(viewer).href, timeout: 30000 });
    await page.evaluate(async () => {
      for (let n = 0; n < 200; n++) {
        if (window.ready?.()) return;
        await new Promise((r) => setTimeout(r, 50));
      }
      throw Error('三维模型或纹理加载失败');
    });
    const sites = await Promise.all((model.streetModels ?? []).map(async item => ({
      ...item, bytes: (await fs.readFile(path.join(media, item.file))).toString('base64'),
    })));
    await fs.writeFile(
      path.join(target, '城市模型.glb'),
      Buffer.from(await page.evaluate(rows => window.exportCity(rows), sites), 'base64'),
    );
    if (geometryOnly) return;
    if (model.roam) {
      await bakeRoam(target,doc,require,page,model.cityAsset,rendered);
      return;
    }
    if (model.stops.some(stop => stop.cityPanorama?.file === 'city-wide-model.jpg')) {
      const wide = await page.evaluate(() => window.cityshot(0, 0));
      await fs.writeFile(path.join(media, 'city-wide-model.jpg'), Buffer.from(wide, 'base64'));
    }
    for (const [i, stop] of model.stops.entries()) {
      if (stop.cityPanorama?.districtFile) {
        const shot=await page.evaluate(index=>window.municipalShot(index),i);
        await fs.writeFile(path.join(media,stop.cityPanorama.districtFile),Buffer.from(shot,'base64'));
      }
      if (stop.approvedView || stop.stableRoute) continue;
      // Match the preview timeline so camera moves are not resampled at playback.
      const fps = Math.max(30, Math.min(60, Math.round(model.fps || 30))),
        count = Math.max(2, Math.ceil(stop.flightSeconds * fps));
      for (let frame = 0; frame < count; frame++) {
        const base64 = await page.evaluate(
          ([index, p]) => window.cityshot(index, p),
          [i, frame / (count - 1)],
        );
        const bytes = Buffer.from(base64, 'base64');
        await fs.writeFile(path.join(scratch, String(frame).padStart(5, '0') + '.jpg'), bytes);
        if (frame === 0 || frame === count - 1)
          await fs.writeFile(path.join(media, (frame ? 'stop-' : 'from-') + i + '.jpg'), bytes);
      }
      await require('@remotion/renderer').RenderInternals.callFf({
        bin: 'ffmpeg',
        logLevel: 'error',
        indent: false,
        binariesDirectory: null,
        args: [
          '-v',
          'error',
          '-framerate',
          String(fps),
          '-i',
          path.join(scratch, '%05d.jpg'),
          '-frames:v',
          String(count),
          '-c:v',
          'libx264',
          '-crf',
          '17',
          '-pix_fmt',
          'yuv420p',
          path.join(media, 'hop-' + i + '.mp4'),
        ],
      });
    }
    const index = path.join(target, 'index.html');
    const html = await fs.readFile(index, 'utf8');
    await fs.writeFile(
      index,
      html.replace(
        '<div id="root">',
        '<nav style="text-align:right;margin:1em auto;max-width:1100px"><a style="color:#bcd3ff" href="./城市全景.html">查看三维全景 ↗</a></nav><div id="root">',
      ),
    );
  } finally {
    await fs.rm(scratch, { recursive: true, force: true });
    await page.close();
  }
}
