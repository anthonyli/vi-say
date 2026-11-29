// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import test from 'node:test';
import {isFlash} from '../../city-story/render-city.mjs';

test('photo QA distinguishes a one-frame brightness reversal from a continuous fade',()=>{
  const pixels=value=>Buffer.alloc(112*64,value);
  assert.equal(isFlash(pixels(180),pixels(30),pixels(180)),true);
  assert.equal(isFlash(pixels(180),pixels(110),pixels(30)),false);
  assert.equal(isFlash(pixels(100),pixels(99),pixels(100)),false);
});
