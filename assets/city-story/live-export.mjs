// SPDX-License-Identifier: Apache-2.0
// Dedicated offline pass. The visible player retains its audio clock and DOM controls.
// Flatten the two WebGL/ink pairs before the browser clears their drawing buffers.
export function filmEncoder({ fps, shots, credits }, paint) {
  const $ = (selector) => document.querySelector(selector);
  const W = 1920,
    H = 1080,
    board = document.createElement('canvas');
  board.width = W;
  board.height = H;
  const ctx = board.getContext('2d', { alpha: false, desynchronized: true });
  const gradient = ctx.createLinearGradient(0, 0, 0, H);
  for (const [x, c] of [
    [0, 'rgba(3,17,30,.366)'],
    [0.19, 'rgba(4,17,26,0)'],
    [0.69, 'rgba(3,18,29,0)'],
    [1, 'rgba(3,18,29,.574)'],
  ])
    gradient.addColorStop(x, c);
  const bg = ctx.createRadialGradient(1210, 227, 0, 1210, 227, 1450);
  bg.addColorStop(0, '#19516a');
  bg.addColorStop(0.57, '#0b2131');
  bg.addColorStop(1, '#050f1d');
  const inkLayer = $('#ink'),
    sceneLayer = $('#landscape'),
    mapLayer = $('#land'),
    arcLayer = $('#arc');
  const serif = '"Songti SC", STSong, serif',
    sans = '"PingFang SC",sans-serif';
  function typeLine(text, x, y, size, face, weight, color, align, track, border, maxWidth) {
    if (!text) return;
    ctx.save();
    ctx.font = weight + ' ' + size + 'px ' + face;
    ctx.letterSpacing = track + 'px';
    ctx.textBaseline = 'middle';
    ctx.textAlign = align;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.shadowColor = '#050e1bef';
    ctx.shadowBlur = border ? 9 : 16;
    ctx.shadowOffsetY = border ? 3 : 4;
    if (border) {
      ctx.lineWidth = border;
      ctx.strokeStyle = '#0e1a26ca';
      ctx.strokeText(text, x, y, maxWidth);
      ctx.shadowBlur = 3;
      ctx.shadowOffsetY = 1;
    }
    ctx.fillStyle = color;
    ctx.fillText(text, x, y, maxWidth);
    ctx.restore();
  }
  async function compose(f) {
    await paint(f);
    const card = credits?.cards?.findLast((c) => c.first <= f);
    const mapVisible = !$('#flight').hidden;
    ctx.fillStyle = mapVisible ? bg : '#142838';
    ctx.fillRect(0, 0, W, H);
    ctx.drawImage(mapVisible ? mapLayer : sceneLayer, 0, 0, W, H);
    ctx.drawImage(mapVisible ? arcLayer : inkLayer, 0, 0, W, H);
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, W, H);
    if (card) {
      ctx.save();
      ctx.globalAlpha = +$('#roll').style.opacity;
      typeLine(card.role, 960, 809, 26, sans, 600, '#ffdc99', 'center', 9, 0, 1710);
      typeLine(card.source, 960, 881, 50, serif, 700, '#fffaf0', 'center', 0.1, 0, 1710);
      ctx.restore();
    } else {
      typeLine($('#title h1').textContent, 84, 88, 49, serif, 800, '#fffbee', 'left', 3.9, 0, 1480);
      typeLine($('#title p').textContent, 86, 141, 20, sans, 550, '#ffdc99', 'left', 2.5, 0, 1480);
      typeLine($('#word').textContent, 1824, 122, 58, serif, 700, '#fff5d4', 'right', 0, 0, 790);
    }
    const en = $('#en').textContent;
    typeLine($('#zh').textContent, 960, en ? 944 : 988, 47, sans, 650, '#fff', 'center', 0.85, 5.3, 1550);
    typeLine(
      en,
      960,
      998,
      29,
      '-apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif',
      550,
      '#fff',
      'center',
      0.5,
      3.6,
      1570,
    );
  }

  const keyFrames = new Set([...shots, ...(credits?.cards || [])].map((item) => item.first));
  const timestamp = (f) => Math.round((f * 1e6) / fps);
  let encoder, next, emitted, error;
  const packets = [];
  return {
    async begin(first) {
      const config = {
        codec: fps > 30 ? 'avc1.64002a' : 'avc1.640029',
        width: W,
        height: H,
        bitrate: 14500000,
        framerate: fps,
        latencyMode: 'realtime',
        hardwareAcceleration: 'prefer-hardware',
        avc: { format: 'annexb' },
      };
      if (typeof VideoEncoder === 'undefined') throw Error('浏览器缺少 WebCodecs');
      if (!(await VideoEncoder.isConfigSupported(config)).supported)
        config.hardwareAcceleration = 'no-preference';
      if (!(await VideoEncoder.isConfigSupported(config)).supported) throw Error('浏览器缺少 H.264 编码器');
      await document.fonts.ready;
      next = emitted = first;
      keyFrames.add(first);
      encoder = new VideoEncoder({
        error: (e) => {
          error = e;
        },
        output(chunk) {
          if (chunk.timestamp !== timestamp(emitted++)) error = Error('编码器改变了帧序');
          const bytes = new Uint8Array(chunk.byteLength);
          chunk.copyTo(bytes);
          packets.push(bytes);
        },
      });
      encoder.configure(config);
    },
    async encode(first, end, last) {
      if (first !== next || end <= first || end > last) throw Error('输出帧区间不连续');
      for (; next < end; next++) {
        await compose(next);
        const t = timestamp(next);
        const frame = new VideoFrame(board, { timestamp: t, duration: timestamp(next + 1) - t });
        try {
          encoder.encode(frame, { keyFrame: next === 0 || next % (2 * fps) === 0 || keyFrames.has(next) });
        } finally {
          frame.close();
        }
        if (encoder.encodeQueueSize > 5) await encoder.flush();
        if (error) throw error;
      }
      await encoder.flush();
      if (error) throw error;
      if (emitted !== next) throw Error('编码帧数与时间轴不符');
      if (end === last) encoder.close();
      // Transfer only the encoded batch. All but the final base64 piece must
      // contain a multiple of three bytes to avoid padding in the middle.
      const data = new Uint8Array(packets.reduce((n, a) => n + a.length, 0));
      let offset = 0;
      for (const a of packets) {
        data.set(a, offset);
        offset += a.length;
      }
      packets.length = 0;
      let text = '';
      for (let i = 0; i < data.length; i += 24576)
        text += btoa(String.fromCharCode(...data.subarray(i, i + 24576)));
      return text;
    },
  };
}
