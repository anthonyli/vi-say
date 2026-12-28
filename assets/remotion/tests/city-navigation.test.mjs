// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {overviewHref, sceneHref} from '../city-navigation.mjs';

const film = 'file:///preview/index.html#route-2';

test('city overview preserves the film position without opening a detail camera', () => {
  for (const frame of [0, 487, 7092]) {
    const url = new URL(overviewHref(frame), film);
    assert.equal(decodeURI(url.pathname), '/preview/城市全景.html');
    assert.equal(url.hash, '#overview');
    assert.deepEqual([...url.searchParams], [['returnFrame', String(frame)]]);
  }
});

test('embedded inspection, camera, drag and route controls retain their own frame', () => {
  for (const query of ['', 'view=2', 'yaw=-0.3&pitch=0.02', 'tour=1']) {
    const url = new URL(sceneHref(487, query), film);
    assert.equal(url.hash, '');
    assert.deepEqual([...url.searchParams], [['frame', '487'], ...new URLSearchParams(query)]);
  }
});
