"""Run with Blender's Python: python tests/shape.py [generated-output-folder].

The segmentation, geometry and rotation tests use no external data. Passing
a folder also verifies the actual GLB, editable BLEND and alpha frames.
"""
import json
import os
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender import shape as model
import bmesh
import bpy
import numpy as np


def expect_failure(rgb,alpha):
    try:
        model.cutout(rgb,alpha)
    except model.Unsuitable:
        return
    raise AssertionError('Should reject unsuitable input')


def check_in_memory():
    # One asymmetric multicolor shape with a genuine handle opening.
    rgb = np.ones((260,220,3),np.float32)
    alpha = np.ones(rgb.shape[:2],np.float32)
    rgb[45:238,52:188] = [.19,.25,.60]
    rgb[110:160,52:188] = [.80,.22,.09]
    rgb[22:165,21:54] = [.22,.19,.18]
    rgb[22:47,54:170] = [.22,.19,.18]
    rgb[49:140,31:59] = 1
    mask, color, info = model.cutout(rgb,alpha)
    assert info['method']=='uniform-background' and not mask[60,21]
    cells, pigment = model.grid(mask,color)
    v,f,c,tint = model.build_volume(cells,pigment,'other')
    edges = np.sort(np.stack((f.ravel(),np.roll(f,1,axis=1).ravel()),axis=1),axis=1)
    keys, counts = np.unique(edges,axis=0,return_counts=True)
    assert np.all(counts==2), 'A closed volume has two faces at each edge'
    assert len(v)-len(keys)+len(f)==0, 'Solid must retain exactly one through-hole'
    assert len(v)>1000 and np.ptp(v[:,1])>.3 and c[:,:3].max()>.36
    # Separate alpha, blank frame, cropped foreground, two objects and clutter.
    _,_,info = model.cutout(rgb,(rgb[:,:,0]<1).astype(np.float32))
    assert info['method']=='alpha'
    expect_failure(np.ones_like(rgb),alpha)
    expect_failure(rgb[70:180],alpha[70:180])
    split = np.ones_like(rgb)
    split[28:213,15:95] = .2
    split[28:213,123:204] = .5
    expect_failure(split,alpha)
    expect_failure(np.random.default_rng(4).random(rgb.shape),alpha)
    expect_failure(np.ones_like(rgb),np.zeros_like(alpha))
    assert model.angles_for(0,360)==[]
    assert model.angles_for(4,360)==[0,90,180,270]
    assert model.angles_for(24,360)[-1]==345
    a = model.angles_for(24,36)
    assert len(a)==24 and [a[i] for i in (0,6,17,23)]==[0,36,-36,0]
    assert a[1] < a[3]-a[2] and np.allclose(a,-np.array(a)[::-1])
    for count in range(4,181):
        a = model.angles_for(count,42)
        assert min(a)==-42 and max(a)==42 and len(a)==count and a[0]==a[-1]==0
    print('OK: white and transparent background, hole, closed mesh, rejects, easing')


def check_outputs(base):
    recipe = json.loads((base/'recipe.json').read_text(encoding='utf-8'))
    assert recipe['illustration'] and recipe['unit']=='relative'
    assert recipe['backEstimated'] and recipe['depthEstimated'] and recipe['sourceViews']==1
    with (base/'product.glb').open('rb') as stream:
        magic,ver,size,n,kind = struct.unpack('<4sIII4s',stream.read(20))
        assert magic==b'glTF' and ver==2 and kind==b'JSON' and size==(base/'product.glb').stat().st_size
        doc = json.loads(stream.read(n))
    assert not doc.get('images') and not doc.get('textures') and not doc['buffers'][0].get('uri')
    attrs = doc['meshes'][0]['primitives'][0]['attributes']
    assert {'POSITION','NORMAL','COLOR_0'}<=set(attrs) and 'TEXCOORD_0' not in attrs
    bpy.context.preferences.filepaths.use_scripts_auto_execute=False
    bpy.ops.wm.open_mainfile(filepath=str(base/'product.blend'),use_scripts=False,load_ui=False)
    scene = bpy.context.scene
    assert not bpy.data.libraries and not bpy.data.texts and not any(i.source=='FILE' for i in bpy.data.images)
    assert scene.render.threads_mode=='FIXED' and scene.render.threads<=3 and scene.cycles.device=='CPU'
    mesh, = [obj.data for obj in scene.objects if obj.type=='MESH']
    assert not mesh.uv_layers and len(mesh.color_attributes)==1
    assert len(mesh.vertices)==recipe['vertices'] and len(mesh.polygons)==recipe['faces']
    bm = bmesh.new()
    bm.from_mesh(mesh)
    assert all(e.is_manifold and e.is_contiguous for e in bm.edges)
    assert all(v.is_manifold for v in bm.verts)
    volume = bm.calc_volume(signed=True)
    assert volume>.001
    bm.free()
    size,count = recipe['size'],recipe['frames']
    assert recipe['angles']==model.angles_for(count,recipe['arc'])
    files = sorted((base/'frames').glob('*.png'))
    assert files==[base/'frames'/f'{i+1:04d}.png' for i in range(count)]
    first = (base/'front.png').read_bytes()
    if files:
        assert files[0].read_bytes()==first
    sums = []
    for path in files or [base/'front.png']:
        im = bpy.data.images.load(str(path),check_existing=False)
        assert list(im.size)==[size,size] and im.channels==4
        pixels = np.empty((size,size,4),np.float32)
        im.pixels.foreach_get(pixels.ravel())
        alpha = pixels[:,:,3]
        assert alpha[[0,-1]].max()==0 and alpha[:,[0,-1]].max()==0
        assert .025<alpha.mean()<.91
        sums.append(int(alpha.sum()))
        bpy.data.images.remove(im)
    if count>=4 and recipe['arc']>=20:
        assert len(set(sums))>=3
    print(json.dumps(dict(vertices=recipe['vertices'],quads=recipe['faces'],volume=round(volume,5),
                          arc=recipe['arc'],frames=count,alpha_area=[min(sums),max(sums)])))


if __name__=='__main__':
    check_in_memory()
    if len(sys.argv)>1:
        check_outputs(Path(sys.argv[1]).resolve())
