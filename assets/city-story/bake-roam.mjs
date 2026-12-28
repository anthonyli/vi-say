// SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
import { pipeline } from 'node:stream/promises';

async function encode(require, fps, directory, frames) {
  // Apply backpressure instead of writing a full sequence of 1080p JPEGs to disk.
  const ff = require('@remotion/renderer').RenderInternals.callFf({
    bin: 'ffmpeg',
    logLevel: 'error',
    indent: false,
    binariesDirectory: null,
    options: { stdin: 'pipe' },
    args: [
      '-v',
      'error',
      '-f',
      'image2pipe',
      '-framerate',
      String(fps),
      '-c:v',
      'mjpeg',
      '-i',
      'pipe:0',
      '-an',
      '-c:v',
      'libx264',
      '-crf',
      '15',
      '-g',
      String(fps),
      '-pix_fmt',
      'yuv420p',
      directory,
    ],
  });
  const output = pipeline(frames, ff.stdin);
  try {
    await Promise.all([ff, output]);
  } catch (e) {
    ff.kill();
    await Promise.allSettled([ff, output]);
    throw e;
  }
}

export async function bakeRoam(target, doc, require, page, cityAsset, rendered = new Map()) {
  const media = path.join(target, 'media'),
    viewer = path.join(target, '城市全景.html');
  const city = path.join(target, '城市模型.glb');
  if (cityAsset) await fs.rename(path.join(media, cityAsset), city);
  const license = path.join(path.dirname(require.resolve('three')), '../LICENSE');
  await fs.copyFile(license, path.join(target, '三维库许可.txt'));
  const files = new Set(['street.glb', ...doc.shots.filter((s) => s.model && !s.region).map((s) => s.model)]);
  for (const file of files) {
    const bytes = await fs.readFile(file === 'street.glb' ? city : path.join(media, file));
    await fs.writeFile(
      path.join(media, file + '.js'),
      'window.roamData??={};window.roamData[' +
        JSON.stringify(file) +
        ']="' +
        bytes.toString('base64') +
        '";',
    );
  }
  await fs.copyFile(new URL('./roam.html', import.meta.url), viewer);
  await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('./roam-view.js', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    outfile: path.join(media, 'roam-view.js'),
    bundle: true,
    minify: true,
  });
  await page.goto({ url: pathToFileURL(viewer).href + '?bake', timeout: 60000 });
  const region = await page.evaluate(() => window.exportDistricts());
  await fs.writeFile(path.join(media, 'districts.glb'), Buffer.from(region, 'base64'));
  await fs.writeFile(
    path.join(media, 'districts.glb.js'),
    'window.roamData??={};window.roamData["districts.glb"]="' + region + '";',
  );
  if (doc.roam.tourPreview) {
    // Render the five real contact frames before committing to long Cycles jobs.
    for (const [i, shot] of doc.shots.entries()) {
      if (shot.role !== 'match') continue;
      for (const [guide, f] of [[shot.arcIn, shot.first], [shot.arcOut, shot.last - 1]]) {
        if (!guide) continue;
        await page.evaluate(([index, frame]) => window.cityDraw(index, frame, { bake: true }), [i, f]);
      }
    }
    return;
  }
  const audit = [],
    cameras = [];
  const { fps, shots, routeStops } = doc;
  for (const [index, shot] of shots.entries()) {
    if (!shot.roam) continue;
    const count = shot.last - shot.first;
    const samples = [];
    const n = shot.model || shot.poses?.length ? count : routeStops[shot.station].frames;
    const directory = path.join(media, shot.file);
    const cycles = rendered.get(shot.file);
    if (shot.cycles && !cycles) throw Error('缺少已配置的三维渲染 ' + shot.label);
    async function* frames() {
      for (let j = 0; j < count; j++) {
        const f = shot.first + j;
        const { jpeg, view, cover } = await page.evaluate(
          async ([i, frame, cyclesJpeg]) => {
            if (!window.cityDraw) throw Error('无法在当前环境建立三维视图');
            const view = await window.cityDraw(i, frame, { bake: true, cyclesJpeg });
            const cover = frame === window.viSayPreview.props.shots[i].first ? window.cityCover : null;
            const jpeg = document.querySelector('canvas').toDataURL('image/jpeg', 0.96).split(',')[1];
            return { view, jpeg, cover };
          },
          [index, f, cycles ? (await cycles.frame(j)).toString('base64') : null],
        );
        const bytes = Buffer.from(jpeg, 'base64');
        if (j === 0) {
          await fs.writeFile(path.join(media, shot.file + '.jpg'), bytes);
          if (doc.credits?.cards?.some((c) => c.file === shot.roamPoster))
            await fs.writeFile(path.join(media, shot.roamPoster), Buffer.from(cover, 'base64'));
        }
        if (!shot.model) cameras.push([f, view.eye, view.pose.slice(0, 3)]);
        if ([0, Math.floor(n / 2), n - 1, count - 1].includes(j))
          samples.push({
            frame: f,
            mode: view.mode,
            progress: view.progress,
            visible: view.visible,
            contour: view.contour,
            textures: view.textures,
            streetWeight: view.streetWeight,
            sha256: createHash('sha256').update(bytes).digest('hex'),
          });
        yield bytes;
      }
    }
    await encode(require, fps, directory, frames());
    // Revisit the camera without the map, route labels or subtitles. Use
    // fractional frames for smooth WebGL motion and the exact Cycles frames
    // for pre-rendered architecture. The roll has its own frame boundaries.
    for (const card of doc.credits?.cards || []) {
      if (card.shot !== index || !card.video) continue;
      async function* cleanFrames() {
        for (let j = 0; j < card.frames; j++) {
          const t = (j * (count - 1)) / Math.max(1, card.frames - 1);
          const source = cycles ? Math.round(t) : t;
          const jpeg = await page.evaluate(
            async ([i, frame, cyclesJpeg]) => {
              await window.cityDraw(i, frame, { bake: true, backgroundOnly: true, cyclesJpeg });
              return document.querySelector('canvas').toDataURL('image/jpeg', 0.96).split(',')[1];
            },
            [index, shot.first + source, cycles ? (await cycles.frame(source)).toString('base64') : null],
          );
          yield Buffer.from(jpeg, 'base64');
        }
      }
      await encode(require, fps, path.join(media, card.video), cleanFrames());
    }
    if (!shot.model && shot.station && shot.first === routeStops[shot.station].first) {
      if (
        samples[0].progress !== 0 ||
        samples.at(-1).progress !== 1 ||
        new Set(samples.map((x) => x.sha256)).size < 3
      )
        throw Error('路线未完整行进 ' + routeStops[shot.station].label);
    }
    console.log(
      '三维镜头',
      index + 1,
      '/',
      shots.length,
      shot.label || routeStops[shot.station].label,
      count,
      '帧',
    );
    audit.push({
      index,
      station: shot.station,
      model: shot.model,
      file: shot.file,
      frames: count,
      samples,
      ...(cycles ? { cycles: cycles.key } : {}),
    });
  }
  await fs.writeFile(path.join(target, '运镜.json'), JSON.stringify({ fps, cameras, audit }));
  // Drop intermediate builder data. Tour and film now share the GLBs and baked tracks.
  await Promise.all(
    ['model-data.js', 'panorama.js', 'texture.js'].map((n) => fs.rm(path.join(media, n), { force: true })),
  );
}
