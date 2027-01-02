# SPDX-License-Identifier: Apache-2.0
"""Offline contract tests for city_live_glb. No project assets or browser required."""
from collections import Counter
import base64
import unittest

import numpy as np

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_live_glb import optimize, read, write


def example(extension=None):
    doc={
        'asset':{'version':'2.0'},'buffers':[{}],'accessors':[],'bufferViews':[],
        'scene':0,'scenes':[{'nodes':[0]}],'nodes':[{'mesh':0}],
        'meshes':[{'primitives':[]}],'materials':[],'textures':[],'images':[]
    }
    if extension:
        doc['extensionsUsed']=[extension]
    blobs=[]
    def view(dat):
        doc['bufferViews'].append({'buffer':0,'byteLength':len(dat)})
        blobs.append(dat)
        return len(blobs)-1
    def accessor(arr,kind):
        arr=np.array(arr,dtype='<f4')
        val={'bufferView':view(arr.tobytes()),'type':kind,'count':len(arr),'componentType':5126}
        if kind=='VEC3':
            val.update(min=arr.min(0).tolist(),max=arr.max(0).tolist())
        doc['accessors'].append(val)
        return len(doc['accessors'])-1
    rng=np.random.default_rng(5)
    n=6201
    for j in range(2):
        normal=rng.standard_normal((n,3));normal/=np.linalg.norm(normal,axis=1,keepdims=True)
        uv=rng.random((n,2))*(4 if j else 1)
        attributes={}
        for k,array in [('POSITION',rng.standard_normal((n,3))),('NORMAL',normal),
                        ('TEXCOORD_0',uv),('COLOR_0',rng.random((n,3)))]:
            attributes[k]=accessor(np.tile(array,(3,1)),'VEC'+str(array.shape[1]))
        prim={'attributes':attributes,'material':j}
        doc['meshes'][0]['primitives'].append(prim)
        bitmap=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        doc['images'].append({'bufferView':view(bitmap),'mimeType':'image/png'})
        doc['textures'].append({'source':j})
        doc['materials'].append({'alphaMode':'MASK','alphaCutoff':.43,
            'pbrMetallicRoughness':{'baseColorTexture':{'index':j}}})
    inp=accessor([0.,1.],'SCALAR')
    out=accessor([[0.,0.,0.],[0.,1.,0.]],'VEC3')
    doc['animations']=[{'samplers':[{'input':inp,'output':out}],
                        'channels':[{'sampler':0,'target':{'node':0,'path':'translation'}}]}]
    return write(doc,blobs,Counter())


class TestGLB(unittest.TestCase):
    def test_draw_stream(self):
        before=example()
        old,b1,_=read(before)
        for exact in (True,False):
            after,metrics=optimize(before,exact=exact)
            d,b2,_=read(after)
            self.assertLess(metrics['gzip_after'],metrics['gzip_before'])
            self.assertEqual(old['animations'],d['animations'])
            self.assertEqual(old['nodes'],d['nodes'])
            self.assertEqual([len(d[k])for k in ('textures','images','materials')],[1,1,1])
            self.assertEqual(d['materials'][0]['alphaMode'],'MASK')
            self.assertEqual(d['materials'][0]['alphaCutoff'],.43)
            self.assertEqual(b1[old['images'][0]['bufferView']],b2[d['images'][0]['bufferView']])
            self.assertEqual(not exact,'KHR_mesh_quantization' in d.get('extensionsRequired',[]))
            for i,p in enumerate(d['meshes'][0]['primitives']):
                index=d['accessors'][p['indices']]
                self.assertEqual(index['componentType'],5123)
                idx=np.frombuffer(b2[index['bufferView']],dtype='<u2')
                for k,j in p['attributes'].items():
                    a0=old['accessors'][j]
                    a=d['accessors'][j]
                    v=d['bufferViews'][a['bufferView']]
                    w=int(a0['type'][-1])
                    oldvals=np.frombuffer(b1[a0['bufferView']],dtype='<f4').reshape(-1,w)
                    tp={5126:'<f4',5122:'<i2',5123:'<u2'}[a['componentType']]
                    newvals=np.frombuffer(b2[a['bufferView']],dtype=tp).reshape(a['count'],-1)[idx,:w]
                    if exact or k=='POSITION' or (i==1 and k=='TEXCOORD_0'):
                        np.testing.assert_array_equal(newvals,oldvals)
                    else:
                        self.assertTrue(a['normalized'])
                        scale=32767 if k=='NORMAL' else 65535
                        if w==3:
                            self.assertEqual(v['byteStride'],8)
                        self.assertLessEqual(np.abs(newvals/scale-oldvals).max(),.500001/scale)
            for key in ('input','output'):
                i=d['animations'][0]['samplers'][0][key]
                self.assertEqual(b1[old['accessors'][i]['bufferView']],b2[d['accessors'][i]['bufferView']])

    def test_explicit_uv_stride(self):
        src,blobs,_=read(example())
        vi=src['meshes'][0]['primitives'][0]['attributes']['TEXCOORD_0']
        src['bufferViews'][src['accessors'][vi]['bufferView']]['byteStride']=8
        result,_=optimize(write(src,blobs,Counter()))
        d,b,_=read(result)
        a=d['accessors'][vi]
        v=d['bufferViews'][a['bufferView']]
        self.assertEqual(a['componentType'],5123)
        self.assertEqual(v['byteStride'],4)
        self.assertEqual(v['byteLength'],v['byteStride']*a['count'])

    def test_preserve_unknown_extension(self):
        src=example('EXT_meshopt_compression')
        dst,stats=optimize(src)
        self.assertEqual(src,dst)
        self.assertIn('EXT_meshopt_compression',stats['note'])

    def test_reject_damaged_container(self):
        with self.assertRaises(ValueError):
            optimize(example()[:-1])

    def test_repeatability(self):
        src=example()
        self.assertEqual(optimize(src)[0],optimize(src)[0])


if __name__=='__main__':
    unittest.main()
