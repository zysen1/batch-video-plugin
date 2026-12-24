"""Build a closed, colored illustrative volume from a single isolated PNG.

Requires Blender 4.5 Python (bpy, numpy). There are no network calls or
external assets. Shape and reverse geometry are estimates, not measurements.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from math import cos, pi, radians

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'TBB_NUM_THREADS'):
    os.environ[key] = '3'

import bpy
import numpy as np

DISCLAIMER = '单图轮廓建模示意。厚度、局部起伏和背面均为估算，背面未采集。颜色经过简化，不复刻文字、标志或未见细节，不能用于尺寸确认或生产。'
RETAKE = '请换用白底或透明底的单件商品正面全图，四周留白，避免投影、场景与遮挡。'


class Unsuitable(ValueError):
    pass


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--category', default='other')
    parser.add_argument('--color', default=None, help='Accepted for compatibility. Colors are measured from the image.')
    parser.add_argument('--frames', type=int, default=24)
    parser.add_argument('--arc',type=float,default=360,
                        help='360 for full turn, or 0–180 degrees each side with easing back to front')
    parser.add_argument('--size', type=int, default=512)
    parser.add_argument('--samples', type=int, default=2)
    a = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    if not (0 <= a.frames <= 180 and 128 <= a.size <= 2048 and 1 <= a.samples <= 128):
        parser.error('Ranges: --frames 0–180, --size 128–2048, --samples 1–128')
    if not (0 <= a.arc <= 180 or a.arc == 360):
        parser.error('Use --arc 360 for a full turn or --arc 0–180 for a front-facing sweep')
    a.out = a.out.expanduser().resolve()
    a.image = a.image.expanduser().resolve()
    if a.out.exists() and (not a.out.is_dir() or any(a.out.iterdir())):
        parser.error('Choose a new or empty folder. Existing work is not overwritten.')
    return a


def read_pixels(path):
    if not path.is_file():
        raise Unsuitable('找不到输入图片。')
    with path.open('rb') as f:
        head = f.read(26)
    if len(head) != 26 or head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR':
        raise Unsuitable('预处理需要 PNG 主图。')
    w, h = (int.from_bytes(head[i:i+4], 'big') for i in (16,20))
    if min(w,h)<96 or w*h > 18_000_000 or max(w,h)>7000:
        raise Unsuitable('主图分辨率不合适。')
    source = bpy.data.images.load(str(path), check_existing=False)
    try:
        source.colorspace_settings.name = 'Non-Color'
        if tuple(source.size) != (w,h):
            raise Unsuitable('主图解码失败。')
        pixels = np.empty((h,w,4), np.float32)
        source.pixels.foreach_get(pixels.ravel())
        step = max(1., max(w,h)/960)
        rgba = pixels[(np.arange(0,h,step)).astype(int)[:,None],np.arange(0,w,step).astype(int)]
    finally:
        bpy.data.images.remove(source)
    # Read the actual stored RGB values, bottom row first. Grid up is world Z.
    return rgba[:,:,:3], rgba[:,:,3]


def biggest(mask):
    """Four-connected run-length labeling, including concave edges and holes."""
    groups, runs, prev = [], [], []
    def root(i):
        while groups[i] != i:
            groups[i] = groups[groups[i]]
            i = groups[i]
        return i
    for y,row in enumerate(mask):
        breaks = np.flatnonzero(np.diff(row,prepend=False,append=False))
        cur = []
        j = 0
        for x,z in zip(breaks[::2],breaks[1::2]):
            i = len(groups)
            if i > 45000:
                raise Unsuitable('背景过于复杂。')
            groups.append(i)
            while j<len(prev) and prev[j][1] <= x:
                j += 1
            k = j
            while k<len(prev) and prev[k][0] < z:
                groups[root(prev[k][2])] = root(i)
                k += 1
            cur.append((x,z,i))
            runs.append((y,x,z))
        prev = cur
    if not runs:
        raise Unsuitable('未检测到可分离的商品。')
    ids = np.fromiter((root(i) for i in range(len(runs))), int)
    sizes = np.bincount(ids, weights=[z-x for y,x,z in runs])
    winner = sizes.argmax()
    if sizes[winner] < sizes.sum()*.90:
        raise Unsuitable('检测到多个主体或背景杂物。')
    out = np.zeros_like(mask)
    for i,(y,x,z) in enumerate(runs):
        if ids[i] == winner:
            out[y,x:z] = True
    return out


def box(a, k):
    if not k:
        return a
    # Separable box mean, zero-extended. Double precision prevents bands.
    for axis in range(2):
        pad = [(0,0)]*a.ndim
        pad[axis] = (k+1,k)
        b = np.cumsum(np.pad(a,pad), axis=axis,dtype=np.float64)
        n = 2*k+1
        a = ((b[n:]-b[:-n]) if axis==0 else (b[:,n:]-b[:,:-n])) / n
    return a.astype(np.float32)


def cutout(rgb, alpha, fine=False):
    h,w = alpha.shape
    pad = max(2,min(h,w)//80)
    border = np.ones_like(alpha, bool)
    border[pad:-pad,pad:-pad] = False
    if np.mean(alpha[border]<.1)>.98:
        mode = 'alpha'
        # The stricter perimeter removes faint shadows. More opaque mesh
        # windows and narrow rods may still be translucent inside a cutout.
        mask = np.where(border, alpha >= .95, alpha >= .45) if fine else alpha>=.95
    else:
        mode = 'uniform-background'
        edge = rgb[border]
        bg = np.median(edge,axis=0)
        delta = np.max(abs(rgb-bg),axis=2)
        noise = np.quantile(delta[border], .965)
        if noise>.09 or np.mean(alpha[border]>.95)<.97:
            raise Unsuitable('边缘背景不够均匀，或主体超出画面。')
        threshold = max(.105,noise*2+.05)
        mask = (delta>threshold) & (alpha>.45)
        if mask.sum()<50 or np.quantile(delta[mask],.65)<max(.18,threshold+.06):
            raise Unsuitable('商品和背景的反差不足。')
    if fine and mode == 'alpha':
        mask = biggest(mask & (box(mask,1)>.20))
    else:
        mask = biggest(box(mask,1)>.48)
    yy,xx = np.where(mask)
    x0,x1,y0,y1 = xx.min(),xx.max()+1,yy.min(),yy.max()+1
    if min(x0,y0,w-x1,h-y1)<1 or mask[border].mean()>.035:
        raise Unsuitable('商品轮廓可能被截断。')
    bw,bh = x1-x0,y1-y0
    if min(bw,bh)<64 or min(bw,bh)/max(bw,bh)<.14 or mask.sum() < max(.04*w*h,.16*bw*bh):
        raise Unsuitable('有效轮廓过小或过于零碎。')
    crop = np.s_[y0:y1,x0:x1]
    return mask[crop],rgb[crop],dict(method=mode, coverage=round(float(mask.mean()),4))


def grid(mask,rgb,fine=False):
    h,w = mask.shape
    step = max(1., max(h,w)/(472 if fine else 342))
    # Cell corner colors are normalized by coverage, so white edges and the
    # invisible RGB of transparent pixels cannot become color fringes.
    radius = max(1 if fine else 0,int(step*.5))
    centers = np.s_[np.minimum(h-1,((np.arange(round(h/step))+.5)*step).astype(int))[:,None],
                    np.minimum(w-1,((np.arange(round(w/step))+.5)*step).astype(int))]
    cov = box(mask,radius)[centers]
    # Prefilter high-frequency weave to avoid moire in motion.
    pigment = box(rgb*mask[:,:,None],radius)
    if fine:
        color = pigment[centers] / np.maximum(.001,cov[:,:,None])
    else:
        color = box(pigment,radius)[centers] / np.maximum(.001,box(box(mask,radius),radius)[centers][:,:,None])
    cells = cov > (.24 if fine else .46)
    cells = biggest(np.where(cells,box(cells,1)>(.19 if fine else .32),box(cells,1)>.71))
    # A pinhole in e.g. a zip pull does not cut through the whole product.
    # Keep the genuinely open spaces below a handle or between straps.
    visited = cells.copy()
    H,W = cells.shape
    for y,x in zip(*np.where(~cells)):
        if visited[y,x]:
            continue
        region = [(y,x)]
        visited[y,x] = True
        exterior = False
        for j,i in region:
            if j in (0,H-1) or i in (0,W-1):
                exterior = True
            for v,u in ((j-1,i),(j+1,i),(j,i-1),(j,i+1)):
                if 0<=u<W and 0<=v<H and not visited[v,u]:
                    visited[v,u] = True
                    region.append((v,u))
        if not exterior and len(region)<(.00004 if fine else .001)*W*H:
            cells[tuple(np.array(region).T)] = True
    # Two quads touching at just one corner would make a non-manifold edge.
    for _ in range(6):
        a,b,c,d = cells[:-1,:-1],cells[1:,1:],cells[1:,:-1],cells[:-1,1:]
        cross = (a == b) & (c == d) & (a != c)
        if not cross.any():
            break
        a[cross] = True
        c[cross] = True
    else:
        raise Unsuitable('局部轮廓无法闭合。')
    weights = cells & (cov>.3)
    color = np.where(weights[:,:,None],color,
                     box(color*weights[:,:,None],2)/np.maximum(.01,box(weights,2)[:,:,None]))
    return cells,color


def distances(interior):
    """Exact distance to the closest boundary point on the coarse grid."""
    x = np.arange(interior.shape[1])[None,:]
    left = x-np.maximum.accumulate(np.where(interior,-1000,x),axis=1)
    right = np.minimum.accumulate(np.where(interior,1000,x)[:,::-1],axis=1)[:,::-1]-x
    horizontal = np.minimum(left,right).astype(np.float32)**2
    y = np.arange(len(interior),dtype=np.float32)
    return np.sqrt(np.array([np.min(horizontal+((y-i)**2)[:,None],axis=0) for i in y]))


def build_volume(cells,colors,category,fine=False):
    h,w = cells.shape
    length = max(h,w)
    unit = 2./length
    active = np.zeros((h+1,w+1),np.int16)
    pigment = np.zeros((*active.shape,3),np.float32)
    for i,j in ((0,0),(1,0),(0,1),(1,1)):
        active[i:i+h,j:j+w] += cells
        pigment[i:i+h,j:j+w] += colors*cells[:,:,None]
    pigment /= np.maximum(1,active[:,:,None])
    inside = active>0
    rows,cols = np.where(inside)
    ids = np.full(inside.shape,-1,dtype=int)
    ids[inside] = np.arange(len(rows))
    corners = [ids[:-1,:-1][cells],ids[:-1,1:][cells],ids[1:,1:][cells],ids[1:,:-1][cells]]
    front = np.stack(corners,axis=1)
    n = len(rows)
    border = []
    for i,(dy,dx) in enumerate(((-1,0),(0,1),(1,0),(0,-1))):
        padded = np.pad(cells,1)
        edge = ~padded[1+dy:1+dy+h,1+dx:1+dx+w][cells]
        border.append(front[edge][:,[i,(i+1)%4]])
    start,end = np.concatenate(border).T
    if len(np.unique(start)) != len(start):
        raise Unsuitable('投影含无法分离的细小交叉轮廓。')
    wall = np.stack((end,start,start+n,end+n),axis=1)
    faces = np.vstack((front,front[:,::-1]+n,wall))
    xz = np.stack((cols-w/2,rows-h/2),axis=1)
    # Smooth the staircase perimeter along its own loops, also around handles.
    prev = np.zeros(n,int)
    prev[end] = start
    for _ in range(3 if fine else 5):
        xz[start] = .5*xz[start]+.25*(xz[prev[start]]+xz[end])

    # Estimate material colors at multiple scales. Do not embed the photograph
    # or copy front print to the reverse. Suppress isolated high-contrast ink.
    def mean(arr, k):
        return box(arr*inside[:,:,None],k)/np.maximum(.001,box(inside,k)[:,:,None])
    field = pigment
    # Suppress high-contrast components narrower than the local color field.
    # The texture is reconstructed from spatial statistics, not photo UVs.
    reference = mean(pigment,max(5,length//17))
    bright = np.max(pigment-reference,axis=2)>.26
    anomalous = (np.max(abs(pigment-reference),axis=2)>.19) | (box(bright,2)>.1)
    safe = inside & ~anomalous
    nearby = box(pigment*safe[:,:,None],max(5,length//26))
    mass = box(safe,max(5,length//26))[:,:,None]
    pigment = np.where(anomalous[:,:,None] & (mass>.18),nearby/np.maximum(.001,mass),pigment)
    near = .67*pigment+.33*mean(pigment,1)
    broad = mean(pigment, max(4,length//23))
    detail = np.max(abs(near-broad),axis=2,keepdims=True)
    weight = np.clip((detail-.065)/.17,0.,1.)
    sampled = near*(1.-weight)+broad*weight
    sampled = .67*sampled+.33*mean(sampled,1)
    if fine:
        sampled = .84*field+.16*sampled
    base = np.median(sampled[inside],axis=0)
    # Correct coarse photographed shadows before studio relighting.
    tones = np.clip(.87*sampled+.13*base+(.19 if fine else .7)*(sampled-mean(sampled,4)),.018,.96)
    backing = np.broadcast_to(base*.98,tones.shape)

    # Offset on BOTH sides of the image plane. A distance field curves every
    # open boundary, including the perimeter of a handle, toward the equator.
    dist = distances(active==4)
    if dist.max()<7:
        raise Unsuitable('轮廓内部缺少足够的连续区域。')
    bulky = category.lower() in ('backpack','bag','luggage','suitcase')
    half = min(min(w,h)*(.305 if bulky else .235),dist.max()*.92)
    smooth = box(box(dist,3),3)
    d = np.clip((.16*dist+.84*smooth)/dist.max(),0.,1.)
    arc = np.sqrt(np.maximum(0.,2*d-d*d))
    shape = .25*arc+.75*np.tanh(d*3.6) if fine else .43*arc+.57*np.tanh(d*4.2)
    shade = (sampled-mean(sampled,9)).mean(axis=2)
    relief = np.clip(shade,-.10,.10)*length*(.035 if fine else .155)*shape
    blend = np.minimum(1.,dist/5)[:,:,None]
    if fine:
        blend = .87+.13*blend
    tones = tones*blend+backing*(1.-blend)
    if bulky:
        grain = np.random.default_rng(610).standard_normal(dist.shape)
        tones = np.clip(tones*(1+.043*grain[:,:,None]),.01,.98)
        backing = np.clip(backing*(1+.04*grain[:,:,None]),.01,.98)
    depth = np.maximum(.6,half*shape)
    reverse = depth*(.79 if bulky else .95)
    fy = -(depth+relief)
    fy[active<4] = -.58
    reverse[active<4] = .58
    def side(y):
        return np.column_stack((xz[:,0],y[inside],xz[:,1]))*unit
    verts = np.vstack((side(fy),side(reverse)))
    # Smooth in three dimensions for rounded sides without pinching holes.
    pairs = np.vstack((faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,3]],faces[:,[3,0]]))
    src,dst = pairs.T
    counts = np.bincount(src)
    for _ in range(3 if fine else 5):
        avg = np.stack([np.bincount(src,verts[dst,i])/counts for i in range(3)],axis=1)
        verts = .52*verts+.48*avg
    srgb = np.vstack((tones[inside],backing[inside]))
    linear = np.where(srgb<.04045,srgb/12.92,((srgb+.055)/1.055)**2.4)
    rgba = np.column_stack((linear,np.ones(2*n))).astype(np.float32)
    return verts,faces,rgba,'#'+''.join(f'{round(x*255):02X}' for x in base)


def mesh_object(verts,faces,rgba,category):
    mesh = bpy.data.meshes.new('Closed relief volume')
    mesh.vertices.add(len(verts))
    mesh.vertices.foreach_set('co',np.asarray(verts,dtype=np.float32).ravel())
    mesh.loops.add(4*len(faces))
    mesh.loops.foreach_set('vertex_index',faces.astype(np.int32).ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set('loop_start',np.arange(0,4*len(faces),4,dtype=np.int32))
    mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),dtype=bool))
    mesh.update(calc_edges=True)
    if mesh.validate():
        raise Unsuitable('模型结构未通过检查。')
    color = mesh.color_attributes.new(name='Sampled color',type='FLOAT_COLOR',domain='POINT')
    color.data.foreach_set('color',rgba.ravel())
    mesh.color_attributes.active_color = color
    obj = bpy.data.objects.new('Single view | estimated volume',mesh)
    obj['note'] = DISCLAIMER
    obj['geometry'] = 'Front silhouette with local surface relief. Reverse and depth estimated.'
    bpy.context.collection.objects.link(obj)
    mat = bpy.data.materials.new('Matte sample | softened vertex colors')
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get('Principled BSDF')
    sample = tree.nodes.new('ShaderNodeVertexColor')
    sample.layer_name = color.name
    sample.location = (-590,340)
    tree.links.new(sample.outputs['Color'],shader.inputs['Base Color'])
    cloth = category.lower() in ('backpack','bag','luggage','garment')
    shader.inputs['Roughness'].default_value = .74 if cloth else .59
    shader.inputs['Sheen Weight'].default_value = .075 if cloth else .025
    shader.inputs['Sheen Tint'].default_value = (.28,.28,.28,1.)
    shader.inputs['Specular IOR Level'].default_value = .25
    if cloth:
        grain = tree.nodes.new('ShaderNodeTexNoise')
        grain.location = (-750,-70)
        grain.inputs['Scale'].default_value = 245
        grain.inputs['Detail'].default_value = 2.1
        bump = tree.nodes.new('ShaderNodeBump')
        bump.location = (-365,-80)
        bump.inputs['Distance'].default_value = .0018
        bump.inputs['Strength'].default_value = .52
        tree.links.new(grain.outputs['Fac'],bump.inputs['Height'])
        tree.links.new(bump.outputs['Normal'],shader.inputs['Normal'])
    mesh.materials.append(mat)
    return obj


def add_weave(obj):
    # Cycles supports procedural textile shaders. The portable GLB keeps
    # the self-contained sampled vertex colors, without these extra nodes.
    tree = obj.data.materials[0].node_tree
    shader = tree.nodes.get('Principled BSDF')
    sample = shader.inputs['Base Color'].links[0].from_socket
    xyz = tree.nodes.new('ShaderNodeTexCoord')
    xyz.location = (-1410,810)
    spin = tree.nodes.new('ShaderNodeMapping')
    spin.location = (-1200,810)
    spin.inputs['Rotation'].default_value[1] = .54
    tree.links.new(xyz.outputs['Object'],spin.inputs['Vector'])
    yarn = tree.nodes.new('ShaderNodeTexWave')
    yarn.location = (-930,810)
    yarn.inputs['Scale'].default_value = 62.
    yarn.inputs['Distortion'].default_value = .76
    yarn.inputs['Detail Scale'].default_value = 3.6
    tree.links.new(spin.outputs['Vector'],yarn.inputs['Vector'])
    gain = tree.nodes.new('ShaderNodeMath')
    gain.operation = 'MULTIPLY_ADD'
    gain.location = (-650,750)
    gain.inputs[1].default_value = .33
    gain.inputs[2].default_value = .835
    tree.links.new(yarn.outputs['Fac'],gain.inputs[0])
    mix = tree.nodes.new('ShaderNodeMixRGB')
    mix.blend_type = 'MULTIPLY'
    mix.location = (-345,490)
    mix.inputs[0].default_value = 1.
    tree.links.new(sample,mix.inputs[1])
    tree.links.new(gain.outputs[0],mix.inputs[2])
    tree.links.new(mix.outputs['Color'],shader.inputs['Base Color'])


def studio(a,verts):
    scene = bpy.context.scene
    scene.unit_settings.system = 'NONE'
    scene.render.engine = 'CYCLES'
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 3
    scene.cycles.device = 'CPU'
    scene.cycles.samples = a.samples
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.denoising_use_gpu = False
    scene.cycles.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    scene.cycles.seed = 27
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = a.size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.filepath = '//renders/'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -.32
    scene.world = bpy.data.worlds.new('Studio ambient')
    scene.world.use_nodes = True
    env = scene.world.node_tree.nodes['Background']
    env.inputs[0].default_value = (.88,.91,.97,1)
    env.inputs[1].default_value = .23
    def aim(obj):
        obj.rotation_euler = (-obj.location).to_track_quat('-Z','Y').to_euler()
    def light(name,pos,energy,w,h,tint):
        data = bpy.data.lights.new(name,'AREA')
        data.energy = energy
        data.shape = 'RECTANGLE'
        data.size = w
        data.size_y = h
        data.color = tint
        lamp = bpy.data.objects.new(name,data)
        bpy.context.collection.objects.link(lamp)
        lamp.location = pos
        aim(lamp)
    light('Warm key',(-3.3,-3.2,3.7),420,3.1,3.8,(1.,.93,.84))
    light('Fill',(3.5,-3.,.8),232,3.3,3.5,(.82,.91,1.))
    light('Silver edge',(2.1,2.4,3.7),585,1.5,3.3,(.84,.93,1.))
    light('Soft strip',(-2.3,1.8,.15),137,1.25,3.,(1.,.97,.96))
    cam = bpy.data.cameras.new('Studio camera')
    cam.type = 'ORTHO'
    radius = np.linalg.norm(verts[:,:2],axis=1)
    cam.ortho_scale = 2.23*float(max(radius.max(),(abs(verts[:,2])+.044*radius).max()))
    camera = bpy.data.objects.new('Studio camera',cam)
    bpy.context.collection.objects.link(camera)
    camera.location = (0,-8,.33)
    aim(camera)
    scene.camera = camera
    return scene


def angles_for(count, arc):
    if arc == 360:
        return [round(i*360/count,6) for i in range(count)]
    if count < 4:
        return [0.,arc,0.][:count]
    edge = max(1,round((count-1)/4))
    # Boundaries land exactly on output frames, even when count is even.
    stops = [(0,0.),(edge,arc),(count-1-edge,-arc),(count-1,0.)]
    angles = []
    for (start,x),(end,y) in zip(stops,stops[1:]):
        for i in range(start,end):
            t = .5-.5*cos(pi*(i-start)/(end-start))
            angles.append(round(x+(y-x)*t,6))
    return angles+[0.]


def main(a):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    fine = a.category.lower() == 'other'
    mask,rgb,info = cutout(*read_pixels(a.image),fine=fine)
    fine = fine and info['method'] == 'alpha'
    cells,colors = grid(mask,rgb,fine=fine)
    verts,faces,rgba,tint = build_volume(cells,colors,a.category,fine=fine)
    obj = mesh_object(verts,faces,rgba,a.category)
    scene = studio(a,verts)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    out = a.out
    out.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out/'product.glb'),export_format='GLB',
        use_selection=True,export_animations=False,export_cameras=False,
        export_lights=False,export_apply=True,export_extras=True)
    if a.category.lower() in ('backpack','bag','luggage','garment'):
        add_weave(obj)
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'product.blend'),compress=True,check_existing=False,relative_remap=False)
    if a.frames:
        (out/'frames').mkdir()
    angles = angles_for(a.frames,a.arc)
    for i,angle in enumerate(angles or [0.]):
        obj.rotation_euler.z = radians(angle)
        scene.render.filepath = str(out/'frames'/f'{i+1:04d}.png' if a.frames else out/'front.png')
        bpy.ops.render.render(write_still=True)
        if i==0 and a.frames:
            shutil.copyfile(scene.render.filepath,out/'front.png')
    desc = dict(template='shape',category=a.category,color=tint,kind='single-view silhouette volume',
                frames=a.frames,size=a.size,samples=a.samples,unit='relative',illustration=True,
                note=DISCLAIMER,depthEstimated=True,backEstimated=True,sourceViews=1,
                contour=info,vertices=len(verts),faces=len(faces),arc=a.arc,angles=angles,
                frame_pattern='frames/%04d.png',first_frame=1,blender=bpy.app.version_string)
    (out/'recipe.json').write_text(json.dumps(desc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(desc,ensure_ascii=False),flush=True)


if __name__ == '__main__':
    try:
        main(options())
    except Unsuitable as exc:
        sys.exit(str(exc)+RETAKE)
