"""Validate the portable output of blender/garment.py using bpy, no rendering.

Run: python tests/garment.py PATH/TO/OUTPUT
"""
import array
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'TBB_NUM_THREADS'):
    os.environ[key] = '3'

import bpy


def check(base):
    recipe = json.loads((base/'recipe.json').read_text(encoding='utf-8'))
    assert recipe['illustration'] and recipe['unit'] == 'relative'
    size, count = recipe['size'], recipe['frames']
    with (base/'product.glb').open('rb') as stream:
        magic, version, size_glb, n, kind = struct.unpack('<4sIII4s', stream.read(20))
        assert magic == b'glTF' and version == 2 and kind == b'JSON'
        assert size_glb == (base/'product.glb').stat().st_size
        data = json.loads(stream.read(n))
        body_len, chunk = struct.unpack('<I4s', stream.read(8))
        assert chunk == b'BIN\0' and not data['buffers'][0].get('uri')
        assert len(data['meshes']) >= 30
        for image in data['images']:
            view = data['bufferViews'][image['bufferView']]
            off = view.get('byteOffset', 0)
            assert off + view['byteLength'] <= body_len
        assert data['images'] and data['textures']
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.ops.wm.open_mainfile(filepath=str(base/'product.blend'), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    assert scene.cycles.device == 'CPU' and scene.render.threads_mode == 'FIXED'
    assert scene.render.threads <= 3 and scene.cycles.samples == recipe['samples']
    assert scene.render.film_transparent and not bpy.data.libraries and not bpy.data.texts
    images = [i for i in bpy.data.images if i.source == 'FILE']
    assert images and all(i.packed_file and min(i.size) >= 128 for i in images)
    names = [m.name.lower() for m in bpy.data.meshes]
    for word in ('collar', 'sleeve', 'chest', 'zip slider', 'cuff', 'pocket', 'raglan'):
        assert any(word in name for name in names), word
    for obj in scene.objects:
        if 'continuous raglan panel' in obj.name:
            w,d,h = obj.dimensions
            assert w > .5 and d > .48 and h > 1.7
    front = base/'front.png'
    views = sorted((base/'frames').glob('*.png'))
    assert views == [base/'frames'/f'{i+1:04d}.png' for i in range(count)]
    if views:
        assert views[0].read_bytes() == front.read_bytes()
    seen, spans = set(), []
    for path in views or [front]:
        seen.add(hashlib.sha256(path.read_bytes()).digest())
        im = bpy.data.images.load(str(path), check_existing=False)
        assert list(im.size) == [size, size] and im.channels == 4
        pixels = array.array('f', [0.])*len(im.pixels)
        im.pixels.foreach_get(pixels)
        alpha = pixels[3::4]
        assert max(alpha[:size] + alpha[-size:] + alpha[::size] + alpha[size-1::size]) == 0
        assert .09 < sum(alpha)/(size*size) < .8
        spans.append(round(sum(alpha[size*(size//2):size*(size//2+1)])))
        bpy.data.images.remove(im)
    assert len(seen) == max(1, count)
    if count >= 4:
        assert max(spans) > 1.6*min(spans), spans
    print(json.dumps(dict(meshes=len(data['meshes']), textures=len(data['images']),
                          views=len(seen), size=size, midwidth=[min(spans),max(spans)])))


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
