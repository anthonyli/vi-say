// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { buildHtmlPreview } from './html-preview.mjs';

export async function versionPreview(doc, assets, target, runtime, options) {
  if (process.env.VI_SAY_PREVIEW_STAGING === '1') {
    return buildHtmlPreview(doc, assets, target, runtime, options);
  }
  await fs.mkdir(path.dirname(target), { recursive: true });
  const temp = await fs.mkdtemp(path.join(path.dirname(target), '.preview-'));
  try {
    const ready = path.join(temp, 'ready');
    await buildHtmlPreview(doc, assets, ready, runtime, options);
    const script = fileURLToPath(new URL('../../scripts/preview_versions.py', import.meta.url));
    return execFileSync(process.env.PYTHON || 'python3', [script, ready, target], {
      encoding: 'utf8',
    }).trim();
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
}
