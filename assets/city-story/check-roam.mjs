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
  if (tabs.length !== 3 || tabs.some((b, i) => b.textContent !== (i === 0 ? '城市全景' : roam.labels[i])))
    throw Error('三维景别与正片不同');
  if (
    [...$('#stop').options].filter((o) => !o.disabled).length !== stops.length ||
    $('#district').options.length !== map.districts.features.length + 1 ||
    $('#detail').options.length !==
      new Set(shots.filter((s) => s.model && !s.region && s.role !== 'overview').map((s) => s.model)).size + 1
  )
    throw Error('三维站点、区县或地标列表不完整');
  layout();
  tabs[0].click();
  await wait((v) => v.overview === '1' && location.hash === '#overview', '主城俯瞰');
  layout();
  $('#area').click();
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
    if ($('#stop').value !== '') throw Error('细看模型时显示了上一个街区站名');
    layout();
    const pose = read().pose.split(',').map(Number);
    const box = canvas.getBoundingClientRect();
    function touch(type, pointerId, x) {
      canvas.dispatchEvent(
        new PointerEvent(type, {
          pointerId,
          pointerType: 'touch',
          clientX: box.left + box.width * x,
          clientY: box.top + 0.44 * box.height,
        }),
      );
    }
    touch('pointerdown', 11, 0.4);
    touch('pointerdown', 12, 0.6);
    touch('pointermove', 12, 0.7);
    touch('pointerup', 12, 0.7);
    touch('pointerup', 11, 0.4);
    await wait((v) => {
      const after = v.pose.split(',').map(Number);
      return (
        after.every(Number.isFinite) &&
        Math.abs(after[5] / pose[5] - 2 / 3) < 0.03 &&
        after.slice(0, 3).some((x, i) => Math.abs(x - pose[i]) > pose[5] * 1e-5)
      );
    }, '双指平移与缩放');
    $('#home').click();
    await wait((v) => v.pose === pose.join(','), '复位后检查模型机位');
    const entries = new Map([...$('#detail').options].filter(o => o.value).map(o => [shots[+o.value].model, o.text]));
    const other = shots.findIndex(s => s.roam && !s.region && s.label &&
      entries.has(s.model) && entries.get(s.model) !== s.label);
    if (other >= 0) {
      location.hash = '#model-' + other;
      await wait((v) => v.view === '2' && +v.frame === shots[other].first, '同一模型的不同取景');
      if ($('#detail').selectedOptions[0]?.text !== shots[other].label || $('#stop').value !== '')
        throw Error('细看标题和当前取景不同');
    }
  }
  location.hash = '#route-0';
  await wait((v) => v.station === '0' && +v.frame === stops[0].first, '路线直达');
  if ($('#stop').value === '' || $('#detail').selectedOptions[0]?.text !== '细看模型')
    throw Error('回到街区后站点或模型选择未恢复');
  $('#run').click();
  await wait((v) => +v.frame > stops[0].first, '自动漫游');
  $('#run').click();
  if (roam.tourPreview) {
    if (!$('#back').hidden || $('#back').hasAttribute('href')) throw Error('独立试逛不应链接到尚未生成的正片');
  } else await wait((v) => $('#back').hash === '#frame-' + v.frame, '返回正片');
  return issues;
}
