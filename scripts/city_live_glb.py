# SPDX-License-Identifier: Apache-2.0
"""Repack embedded glTF 2.0 models as standalone, immediately loadable GLBs.

Uses NumPy. No remeshing, image transcoding, decoder, network, or JS runtime.
Draw-order-preserving welding compares complete vertex records. The default
profile also uses standard normalized 16-bit attributes for eligible colours,
UVs, and KHR_mesh_quantization normals. Use --exact to retain all sample values.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import zlib
import numpy as np

DTYPE = {5120:'i1',5121:'u1',5122:'<i2',5123:'<u2',5125:'<u4',5126:'<f4'}
DIM = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}
SAFE = {'KHR_materials_unlit', 'KHR_lights_punctual', 'KHR_mesh_quantization',
        'KHR_texture_transform', 'KHR_materials_emissive_strength'}
SEMANTICS = {'POSITION','NORMAL','TANGENT','TEXCOORD_0','TEXCOORD_1','COLOR_0','COLOR_1'}
QEXT = 'KHR_mesh_quantization'


def compact(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def gzip_bytes(data, level=6):
    compressor = zlib.compressobj(level, zlib.DEFLATED, 31)
    return len(compressor.compress(data)) + len(compressor.flush())


def read(data):
    """Return the JSON document, embedded views, and a reason to skip unusual containers."""
    if len(data)<20 or struct.unpack_from('<4sII',data)!=(b'glTF',2,len(data)):
        raise ValueError('Expected a complete glTF 2.0 binary')
    n, tag = struct.unpack_from('<I4s',data,12)
    if tag!=b'JSON' or n%4 or 20+n>len(data):
        raise ValueError('Malformed JSON chunk')
    doc=json.loads(data[20:20+n])
    if len(data)<28+n or len(doc.get('buffers',[]))!=1 or 'uri' in doc['buffers'][0]:
        return doc, [], 'No single embedded buffer'
    m, tag=struct.unpack_from('<I4s',data,20+n)
    if tag!=b'BIN\0' or len(data)!=28+n+m or m%4:
        return doc, [], 'Unexpected or additional binary chunk'
    raw=memoryview(data)[28+n:]
    cap=doc['buffers'][0]['byteLength']
    if not 0<=len(raw)-cap<=3:
        raise ValueError('Incorrect buffer byteLength')
    if any('uri' in im for im in doc.get('images', [])):
        return doc, [], 'External images'
    extensions=(set(doc.get('extensionsUsed',[]))|set(doc.get('extensionsRequired',[])))-SAFE
    if extensions:
        return doc, [], 'Preserved unfamiliar extension(s) '+', '.join(sorted(extensions))
    blobs=[]
    for v in doc.get('bufferViews', []):
        start=v.get('byteOffset',0)
        end=start+v['byteLength']
        if v.get('buffer',0)!=0 or not 0<=start<=end<=cap:
            raise ValueError('Out-of-range bufferView')
        blobs.append(raw[start:end])
    return doc, blobs, ''


def write(doc, blobs, metrics):
    """Share exact byte ranges, retaining each original view's stride/target and IDs."""
    out=bytearray()
    offsets={}
    for view, dat in zip(doc['bufferViews'], blobs, strict=True):
        key=sha256(dat).digest()
        if key in offsets:
            start=offsets[key]
            metrics['repeated_view_bytes']+=len(dat)
        else:
            start=offsets[key]=len(out)
            out.extend(dat)
            out.extend(b'\0'*(-len(out)%4))
        view.update(byteOffset=start,byteLength=len(dat))
    doc['buffers'][0]['byteLength']=len(out)
    js=compact(doc).encode()
    js+=b' '*(-len(js)%4)
    result=struct.pack('<4sIII4s',b'glTF',2,28+len(js)+len(out),len(js),b'JSON')+js
    return result+struct.pack('<I4s',len(out),b'BIN\0')+out


def simplify_tables(doc, blobs, metrics):
    """Merge structurally identical bindings only. Distinct names and extras are retained."""
    # The web viewer asks the loader for every listed texture. Discard assets
    # that are not bound to any material so it need not decode unused bitmaps.
    def bindings():
        for mat in doc.get('materials',[]):
            for group in (mat,mat.get('pbrMetallicRoughness',{})):
                for name,tex in group.items():
                    if name.endswith('Texture') and isinstance(tex,dict) and 'index' in tex:
                        yield tex
    def keep(key, wanted):
        src=doc.get(key,[])
        ids=[i for i in range(len(src)) if i in wanted]
        if len(ids)!=len(src):
            metrics['removed_'+key]=len(src)-len(ids)
            if ids:
                doc[key]=[src[i] for i in ids]
            else:
                del doc[key]
        return {orig:j for j,orig in enumerate(ids)}
    texmap=keep('textures',{t['index'] for t in bindings()})
    for ref in bindings():
        ref['index']=texmap[ref['index']]
    old_images={t['bufferView'] for t in doc.get('images',[])}
    imap=keep('images',{t['source'] for t in doc.get('textures',[])})
    for t in doc.get('textures',[]):
        t['source']=imap[t['source']]
    def collapse(key):
        unique={}
        out=[]
        remap=[]
        for item in doc.get(key,[]):
            ref=item
            if key=='images':
                ref={**item,'bufferView':sha256(blobs[item['bufferView']]).hexdigest()}
            j=json.dumps(ref,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            if j not in unique:
                unique[j]=len(out)
                out.append(item)
            remap.append(unique[j])
        if len(out)<len(remap):
            metrics['merged_'+key]=len(remap)-len(out)
            doc[key]=out
        return remap
    remap=collapse('images')
    for d in doc.get('textures',[]):
        if 'source' in d:
            d['source']=remap[d['source']]
    remap=collapse('textures')
    for d in doc.get('materials',[]):
        for group in (d,d.get('pbrMetallicRoughness',{})):
            for key,tex in group.items():
                if key.endswith('Texture') and isinstance(tex,dict) and 'index' in tex:
                    tex['index']=remap[tex['index']]
    remap=collapse('materials')
    for mesh in doc.get('meshes',[]):
        for prim in mesh['primitives']:
            if 'material' in prim:
                prim['material']=remap[prim['material']]


    images={t['bufferView'] for t in doc.get('images',[])}
    orphans=old_images-images
    if orphans:
        _,used_views=references(doc)
        for i in orphans-used_views.keys():
            # Keep original accessor and view IDs stable; remove orphan payloads.
            metrics['removed_image_bytes']+=len(blobs[i])
            blobs[i]=memoryview(b'\0')
            doc['bufferViews'][i]['byteLength']=1


def references(doc):
    used=Counter()
    for mesh in doc.get('meshes',[]):
        for p in mesh['primitives']:
            used.update(p.get('attributes',{}).values())
            for t in p.get('targets',[]):
                used.update(t.values())
            if 'indices' in p:
                used[p['indices']]+=1
    for a in doc.get('animations',[]):
        for s in a['samplers']:
            used.update([s['input'],s['output']])
    for s in doc.get('skins',[]):
        if 'inverseBindMatrices' in s:
            used[s['inverseBindMatrices']]+=1
    views=Counter()
    for a in doc.get('accessors',[]):
        if 'bufferView' in a:
            views[a['bufferView']]+=1
        if 'sparse' in a:
            views.update(a['sparse'][k]['bufferView'] for k in ['indices','values'])
    views.update(x['bufferView'] for x in doc.get('images',[]))
    return used,views


def fetch(doc,blobs,acc_idx,used,views):
    a=doc['accessors'][acc_idx]
    i=a.get('bufferView')
    dim=DIM.get(a['type'])
    if i is None or dim is None or used[acc_idx]!=1 or views[i]!=1:
        return None
    v=doc['bufferViews'][i]
    if any(k in a for k in ('sparse','extensions')) or 'extensions' in v or a.get('byteOffset',0):
        return None
    dt=np.dtype(DTYPE[a['componentType']])
    if v.get('byteStride',dim*dt.itemsize)!=dim*dt.itemsize or len(blobs[i])!=a['count']*dim*dt.itemsize:
        return None
    return np.frombuffer(blobs[i],dtype=dt).reshape(a['count'],dim)


def encode(semantic, matrix, exact):
    """Keep positions, UV seams outside 0..1, alpha channels and animation channels exact."""
    if exact or matrix.dtype!=np.dtype('<f4') or semantic not in {'NORMAL','COLOR_0','COLOR_1','TEXCOORD_0','TEXCOORD_1'}:
        return matrix, None
    if not len(matrix) or not np.isfinite(matrix).all():
        return matrix, None
    normal=semantic=='NORMAL'
    if matrix.shape[1] not in (2,3) or matrix.min()<(-1 if normal else 0) or matrix.max()>1:
        return matrix,None
    scale=32767 if normal else 65535
    code=5122 if normal else 5123
    out=np.rint(matrix.astype(np.float64)*scale).astype(DTYPE[code])
    if out.shape[1]==3:
        out=np.pad(out,((0,0),(0,1)))
    return out,code


def get_indices(data):
    limit=int(data.max())
    code=5121 if limit<255 else 5123 if limit<65535 else 5125
    return np.ascontiguousarray(data,dtype=DTYPE[code]).reshape(-1,1),code


def welded(matrices,indices):
    """Deduplicate whole records; rebuild indices in the original primitive's draw order."""
    parts=[np.ascontiguousarray(a).view(np.uint8) for a in matrices.values()]
    keys=np.concatenate(parts,axis=1)
    records=keys.view('V'+str(keys.shape[1])).ravel()
    _,first,inverse=np.unique(records,return_index=True,return_inverse=True)
    if len(first)>=len(keys):
        return None
    permutation=first.argsort()
    order=first[permutation]
    mapping=permutation.argsort()[inverse.ravel()]
    ind,code=get_indices(mapping if indices is None else mapping[indices.ravel()])
    return {k:v[order] for k,v in matrices.items()},ind,code


def compressed_size(matrices,indices):
    buffers=[*matrices.values()]
    if indices is not None:
        buffers.append(indices)
    return sum(len(zlib.compress(a,2)) for a in buffers)


def apply_data(doc, blobs, accessor, matrix, new_type=None, index=False):
    a=doc['accessors'][accessor]
    v=doc['bufferViews'][a['bufferView']]
    a['count']=len(matrix)
    if new_type is not None:
        a['componentType']=new_type
        if not index:
            a['normalized']=True
        if index:
            v.pop('byteStride',None)
        elif matrix.shape[1]!=DIM[a['type']] or 'byteStride' in v:
            # A tightly packed FLOAT VEC2 can explicitly declare stride 8.
            # Once narrowed to USHORT it must advance by 4, not the old 8.
            v['byteStride']=matrix.shape[1]*matrix.dtype.itemsize
        for label,fn in [('min',np.min),('max',np.max)]:
            if label in a:
                a[label]=fn(matrix[:,:DIM[a['type']]],axis=0).tolist()
    dat=memoryview(np.ascontiguousarray(matrix)).cast('B')
    blobs[a['bufferView']]=dat
    v['byteLength']=len(dat)
    width=DIM[a['type']]*np.dtype(DTYPE[a['componentType']]).itemsize
    if len(dat)!=len(matrix)*v.get('byteStride',width):
        raise ValueError('Packed vertex stride does not match its bufferView')


def optimize_primitive(doc,blobs,p,metrics,exact,used,views):
    attrs=p['attributes']
    if (p.get('mode',4)!=4 or p.get('targets') or p.get('extensions') or
        'POSITION' not in attrs or not set(attrs)<=SEMANTICS):
        return
    original={k:fetch(doc,blobs,a,used,views) for k,a in attrs.items()}
    if any(a is None for a in original.values()):
        return
    n=len(original['POSITION'])
    if n<3 or any(len(a)!=n for a in original.values()):
        return
    old_indices=None
    if 'indices' in p:
        old_indices=fetch(doc,blobs,p['indices'],used,views)
        if old_indices is None or old_indices.shape[1]!=1 or not len(old_indices):
            return
        if old_indices.max()>=n:
            raise ValueError('Out-of-range mesh index')
    data={}
    codes={}
    for k,a in original.items():
        data[k],codes[k]=encode(k,a,exact)
    indices,code=(None,None) if old_indices is None else get_indices(old_indices)
    if n>=12:
        weld=welded(data,indices)
        if weld is not None:
            new,idx,idcode=weld
            overhead=0 if indices is not None else 96
            if compressed_size(new,idx)+overhead<compressed_size(data,indices):
                data,indices,code=new,idx,idcode
    if len(data['POSITION'])!=n:
        metrics['welded_vertices']+=n-len(data['POSITION'])
    for k,i in attrs.items():
        apply_data(doc,blobs,i,data[k],codes[k])
        if codes[k] is not None:
            metrics['normalized_'+k]+=len(data[k])
        if k=='NORMAL' and codes[k] is not None:
            for key in ('extensionsUsed','extensionsRequired'):
                if QEXT not in doc.setdefault(key,[]):
                    doc[key].append(QEXT)
    if indices is not None:
        if 'indices' not in p:
            p['indices']=len(doc['accessors'])
            doc['accessors'].append({'bufferView':len(blobs),'type':'SCALAR','componentType':code})
            doc['bufferViews'].append({'buffer':0,'target':34963})
            blobs.append(b'')
        apply_data(doc,blobs,p['indices'],indices,code,True)


def optimize(source, *, exact=False, level=6):
    """Accept bytes. Return validated GLB bytes and metrics. Never enlarge the gzip payload."""
    doc, blobs, reason=read(source)
    before=gzip_bytes(source,level)
    result=source
    after=before
    metrics=Counter()
    if not reason and blobs:
        simplify_tables(doc,blobs,metrics)
        used,views=references(doc)
        for mesh in doc.get('meshes',[]):
            for prim in mesh['primitives']:
                optimize_primitive(doc,blobs,prim,metrics,exact,used,views)
        candidate=write(doc,blobs,metrics)
        candidate_size=gzip_bytes(candidate,level)
        if candidate_size>=before or len(candidate)>len(source):
            reason='Kept original: no size benefit'
            metrics.clear()
        else:
            read(candidate)
            result,after=candidate,candidate_size
    return result,dict(input_bytes=len(source),output_bytes=len(result),gzip_before=before,
                       gzip_after=after,sha256=sha256(result).hexdigest(),changes=dict(metrics),note=reason)


def save(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('models',type=Path,nargs='+',help='GLB files, optionally expanded by a shell wildcard')
    parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--report',type=Path,help='Optional statistics JSON')
    parser.add_argument('--exact',action='store_true',help='No lossy changes and no new extensions')
    parser.add_argument('--level',type=int,choices=range(1,10),default=6,help='gzip level for measurements only')
    parser.add_argument('--jobs',type=int,default=1,choices=range(1,17))
    args=parser.parse_args()
    paths=args.models
    if len({p.name.casefold() for p in paths})!=len(paths):
        parser.error('All input filenames must be distinct')
    sources={p.resolve() for p in paths}
    targets=[args.out_dir/p.name for p in paths]
    if any(q.resolve() in sources for q in targets) or (args.report and args.report.resolve() in sources|{q.resolve() for q in targets}):
        parser.error('Input, output and report paths must not overlap')
    args.out_dir.mkdir(parents=True,exist_ok=True)
    def one(q):
        model,dest=q
        output,stats=optimize(model.read_bytes(),exact=args.exact,level=args.level)
        save(dest,output)
        print(model.name,stats['gzip_before'],'->',stats['gzip_after'],stats['note'],flush=True)
        return dict(name=model.name,**stats)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows=list(pool.map(one,zip(paths,targets)))
    total={k:sum(s[k] for s in rows) for k in ('input_bytes','output_bytes','gzip_before','gzip_after')}
    print(compact(total))
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        write_report=dict(level=args.level,exact=args.exact,total=total,files=rows)
        save(args.report,(json.dumps(write_report,ensure_ascii=False,indent=2)+'\n').encode())


if __name__=='__main__':
    main()
