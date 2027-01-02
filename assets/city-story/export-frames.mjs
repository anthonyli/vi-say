// SPDX-License-Identifier: Apache-2.0
// ego-browser nodejs entry. The runner supplies one private temporary page.
const fs = await import('node:fs/promises');
const task = await createTaskSpace(job.space);
const page = task.page('p1');
await page.goto(job.uri);
console.log((await page.snapshot()).slice(0, 130));
await page.evaluate(async first => {
  if (!window.cityFilm) throw Error(document.querySelector('#status')?.textContent || '三维导出页未启动');
  await window.cityFilm.begin(first);
}, job.first);
const out = await fs.open(job.track, 'wx');
try {
  for (let f = job.first; f < job.last; f += 32) {
    const end = Math.min(f + 32, job.last);
    const data = await page.evaluate(async args => window.cityFilm.encode(...args), [f, end, job.last]);
    await out.writeFile(Buffer.from(data, 'base64'));
    if (end === job.last || (end - job.first) % 960 === 0) console.log('已绘制至第', end, '帧');
  }
} finally {
  await out.close();
}
