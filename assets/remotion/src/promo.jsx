// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import React, {useLayoutEffect, useRef} from 'react';
import {cancelRender, continueRender, delayRender, useCurrentFrame} from 'remotion';
import * as THREE from 'three';
import {createPromoPainter} from '../effects/promo-motion.mjs';

async function loadImage([key, url]) {
  const image = new Image();
  image.src = url;
  try { await image.decode(); }
  catch { throw new Error('Cannot decode promo image: ' + key); }
  return [key, image];
}

export function PromoCanvas({timeline}) {
  const frame = useCurrentFrame();
  const canvas = useRef(null);
  const painter = useRef(null);
  const seconds = useRef(0);

  useLayoutEffect(() => {
    let active = true;
    const handle = delayRender('Load promo images');
    Promise.all(Object.entries(timeline.images).map(loadImage)).then(entries => {
      if (!active) return;
      painter.current = createPromoPainter(canvas.current.getContext('2d'), timeline, Object.fromEntries(entries), THREE);
      painter.current.draw(seconds.current);
      continueRender(handle);
    }).catch(error => { if (active) cancelRender(error); });
    return () => {
      active = false;
      if (!painter.current) continueRender(handle);
      painter.current?.dispose();
      painter.current = null;
    };
  }, [timeline]);

  useLayoutEffect(() => {
    seconds.current = frame / timeline.fps;
    painter.current?.draw(seconds.current);
  }, [frame, timeline]);

  return <canvas ref={canvas} width={timeline.width} height={timeline.height}
    style={{position: 'absolute', inset: 0, width: '100%', height: '100%'}} />;
}

export default function promoContent({props}) {
  const {width, height, fps, duration, title} = props;
  return {
    component: PromoCanvas, inputProps: {timeline: props}, title, silent: true,
    meta: {width, height, fps, durationInFrames: Math.round(duration * fps)},
  };
}
