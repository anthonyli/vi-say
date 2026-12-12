// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import fs from 'node:fs/promises';
import {createRequire} from 'node:module';
import os from 'node:os';
import path from 'node:path';
import {test} from 'node:test';
import {bundleForRender, runtimeLocation} from '../runtime.mjs';

test('render jobs share dependencies and disable caching on the Remotion bundle call', async () => {
  const runtime = {dir: 'shared', bundler: {bundle: options => options}};
  const job = {entryPoint: 'entry.jsx', outDir: 'job/bundle', webpackOverride: config => config};
  assert.deepEqual(await bundleForRender(runtime, job), {...job, rootDir: 'shared', enableCaching: false});
});

test('the installed Remotion bundler leaves no webpack packs after a real build', async t => {
  const shared = await runtimeLocation();
  if (!existsSync(path.join(shared, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(shared, 'package.json'));
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'vi-say-bundle-test-'));
  t.after(() => fs.rm(dir, {recursive: true, force: true}));
  const entryPoint = path.join(dir, 'entry.jsx');
  const outDir = path.join(dir, 'bundle');
  await fs.writeFile(path.join(dir, 'package.json'), '{}');
  await fs.writeFile(entryPoint, "import {registerRoot} from 'remotion'; registerRoot(() => null);");
  const modules = [path.join(shared, 'node_modules')];
  await bundleForRender({dir, bundler: require('@remotion/bundler')}, {
    entryPoint, outDir,
    webpackOverride: config => ({...config, resolve: {...config.resolve, modules},
      resolveLoader: {...config.resolveLoader, modules}}),
  });
  await fs.access(path.join(outDir, 'index.html'));
  assert.equal(existsSync(path.join(dir, 'node_modules/.cache/webpack')), false);
});
