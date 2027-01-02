// SPDX-License-Identifier: Apache-2.0
// Read only the model on screen and the next model. Off-line, even on file://.
import { unpackGLB } from './packed-glb.mjs';

export function openStore({ files, blocks }, source = (id) => document.getElementById('part-' + id)?.textContent) {
  const pending = new Map();
  async function inflate(id) {
    const [gzip, length] = blocks[id];
    const text = await source(id);
    if (!text) throw Error('找不到离线数据 ' + id);
    let bytes = unpackGLB(text);
    if (gzip) {
      if (!globalThis.DecompressionStream) throw Error('请使用支持本地解压的新版浏览器打开');
      const pipe = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
      bytes = new Uint8Array(await new Response(pipe).arrayBuffer());
    }
    if (bytes.length !== length) throw Error('离线数据不完整 ' + id);
    return bytes;
  }
  function read(id) {
    if (!pending.has(id)) pending.set(id, inflate(id).finally(() => pending.delete(id)));
    return pending.get(id);
  }
  return async function asset(name) {
    const file = files[name];
    if (!file) throw Error('找不到资源 ' + name);
    const main = await read(file.block);
    if (!file.join) return main;
    const out = new Uint8Array(file.size);
    let offset = 0, cursor = 0;
    // Copy any intervening indices, padding and metadata byte-for-byte.
    for (const [pos, id] of file.join) {
      out.set(main.subarray(cursor, cursor + pos - offset), offset);
      cursor += pos - offset;
      const part = await read(id);
      out.set(part, pos);
      offset = pos + part.length;
    }
    if (file.size - offset !== main.length - cursor) throw Error('模型分段错位 ' + name);
    out.set(main.subarray(cursor), offset);
    return out;
  };
}
