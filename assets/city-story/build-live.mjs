// SPDX-License-Identifier: Apache-2.0
// Only bundle the WebGL player. This path never invokes the video renderer.
import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {prepareRuntime} from '../remotion/runtime.mjs';

const {dir} = await prepareRuntime();
const require = createRequire(path.join(dir, 'package.json'));
const licenses = await Promise.all(['three','react','react-dom'].map(name=>{
  const dir=path.dirname(require.resolve(name==='three'?name:name+'/package.json'));
  return fs.readFile(path.resolve(dir,name==='three'?'../LICENSE':'LICENSE'),'utf8');
}));
await require('esbuild').build({
  entryPoints:[fileURLToPath(new URL('./live-player.js', import.meta.url))],
  outfile:path.resolve(process.argv[2]),
  nodePaths:require.resolve.paths('three'),
  banner:{js:'/*!\n' + licenses.join('\n') + '\n*/'},
  bundle:true, legalComments:'inline', minify:true,
  // Only the named canvas entry is used. The wrapper is for Remotion exports.
  plugins:[{name:'canvas-only', setup(build) {
    build.onResolve({filter:/^(react|remotion)$/}, args=>({path:require.resolve(args.path),sideEffects:false}));
  }}],
  define:{'process.env.NODE_ENV':'"production"',__CITY_SINGLE_FILE__:'true',
    __CITY_EXPORT__:JSON.stringify(process.argv.includes('--export'))},
  target:['chrome107','safari16.4','firefox116']
});
