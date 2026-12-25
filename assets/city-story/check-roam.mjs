// SPDX-License-Identifier: Apache-2.0
// Runs in the exported local page. Exercise controls, not just the frame production API.
export async function checkTour() {
  const { map, routeStops: stops, shots, roam } = window.viSayPreview.props;
  const $ = (q) => document.querySelector(q);
  const canvas = $('canvas');
  const read = () => canvas.dataset;
  const tabs = [...document.querySelectorAll('nav button')];
  const issues = [];
  const wait = async (test, message) => {
    const deadline = performance.now() + 15000;
    do {
      await new Promise(requestAnimationFrame);
      if ($('#error').textContent) throw Error($('#error').textContent);
      if (test(read())) return;
    } while (performance.now() < deadline);
    throw Error('三维交互未就绪 ' + message);
  };
  const choose = (selector, index) => {
    const list = $(selector);
    list.selectedIndex = index;
    list.dispatchEvent(new Event('change', { bubbles: true }));
  };
  function layout() {
    const box = canvas.getBoundingClientRect();
    for (const item of document.querySelectorAll('button, select, a')) {
      if (!item.getClientRects().length) continue;
      const rect = item.getBoundingClientRect();
      if (
        rect.left < box.left - 1 ||
        rect.top < box.top - 1 ||
        rect.right > box.right + 1 ||
        rect.bottom > box.bottom + 1
      ) {
        issues.push(innerWidth + 'px 三维控件越界 ' + (item.getAttribute('aria-label') || item.textContent));
      }
    }
  }
  await wait((v) => v.station === '0' && v.pose, '初始街区');
  if (tabs.length !== 3 || tabs.some((b, i) => b.textContent !== roam.labels[i]))
    throw Error('三维景别与正片不同');
  if (
    $('#stop').options.length !== stops.length ||
    $('#district').options.length !== map.districts.features.length + 1 ||
    $('#detail').options.length !==
      new Set(shots.filter((s) => s.model && !s.region).map((s) => s.model)).size + 1
  )
    throw Error('三维站点、区县或地标列表不完整');
  layout();
  tabs[0].click();
  await wait((v) => v.view === '0' && !$('#district').hidden, '全市');
  choose('#district', 1);
  await wait((v) => v.district === '0' && location.hash === '#city-0', '选择区县');
  layout();
  tabs[1].click();
  await wait((v) => v.view === '1' && !$('#stop').hidden, '街区');
  const last = stops.length - 1;
  choose('#stop', last);
  await wait((v) => +v.station === last && +v.progress === 1 && location.hash === '#route-' + last, '末站');
  const before = read().pose;
  canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: -180 }));
  await wait((v) => v.pose !== before, '街区缩放');
  if ($('#detail').options.length > 1) {
    choose('#detail', 1);
    await wait((v) => v.view === '2' && location.hash.startsWith('#model-'), '实物细看');
    layout();
  }
  location.hash = '#route-0';
  await wait((v) => v.station === '0' && +v.frame === stops[0].first, '路线直达');
  $('#run').click();
  await wait((v) => +v.frame > stops[0].first, '自动漫游');
  $('#run').click();
  await wait((v) => $('#back').hash === '#frame-' + v.frame, '返回正片');
  return issues;
}
