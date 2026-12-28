// SPDX-License-Identifier: Apache-2.0
const viewer = './城市全景.html';

// The overview opens above the city, even when the film is showing a close-up.
// Its return position belongs to the film, not to the viewer's camera.
export function overviewHref(returnFrame) {
  return `${viewer}?returnFrame=${returnFrame}#overview`;
}

export function sceneHref(frame, query = '') {
  return `${viewer}?frame=${frame}${query ? '&' + query : ''}`;
}
