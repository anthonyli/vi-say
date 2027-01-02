// SPDX-License-Identifier: Apache-2.0
// References are ordinary HTML links. The printed reader has no script of
// its own and can jump straight into the already open WebGL context.
export function liveReader(dialog, asset, navigate) {
  const root = dialog.querySelector('article').attachShadow({mode:'open'});
  const close = dialog.querySelector('button');
  close.onclick = () => dialog.close();
  let pending;
  async function load() {
    const text = new TextDecoder().decode(await asset('reader'));
    const content = document.createElement('template');
    content.innerHTML = text;
    root.append(content.content);
  }
  function scroll(name) {
    const block = root.getElementById(name);
    if (!block) return;
    if (block.tagName==='DETAILS') block.open=true;
    block.scrollIntoView({block:'start',behavior:'instant'});
  }
  root.addEventListener('click', e=>{
    const anchor=e.target.closest('a');
    const href=anchor?.getAttribute('href');
    if (!href?.startsWith('#')) return;
    e.preventDefault();
    const key=href.slice(1);
    if (/^(?:overview|city|film|(?:route|frame|inspect|feature|model|vista|district)-\d+)$/.test(key)) {
      dialog.close();
      navigate(key);
    } else scroll(key);
  });
  return async function open(name) {
    if(!dialog.open) dialog.showModal();
    await (pending??=load());
    if(dialog.open && name) scroll(name);
  };
}
