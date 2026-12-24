"""Build a reusable, unbranded over-ear headphone study in Blender.

Run with a bpy-enabled Python, or with blender -b -P headphones.py -- ...
All geometry uses proportions, not measured physical dimensions. The knit
swatches are generated in memory, packed into the .blend and embedded in GLB.
"""
import argparse
from array import array
import json
from math import cos, sin, tau, sqrt, radians, atan2, copysign, exp
import os
from pathlib import Path
import re
import shutil
import sys

for var in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS',
            'MKL_NUM_THREADS', 'OPENIMAGEIO_THREADS'):
    os.environ[var] = '3'


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True, type=Path, help='New or empty output folder')
    p.add_argument('--color', default='#355548', help='sRGB shell colour, #RRGGBB')
    p.add_argument('--frames', type=int, default=24, help='One turn, or 0 for a still')
    p.add_argument('--size', type=int, default=512)
    p.add_argument('--samples', type=int, default=2)
    a = p.parse_args(argv)
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}', a.color):
        p.error('请输入 #RRGGBB 格式的颜色')
    if a.frames != 0 and not 2 <= a.frames <= 360:
        p.error('转台可选 2–360 帧，单图请设置为 0')
    if not 128 <= a.size <= 4096 or not 1 <= a.samples <= 256:
        p.error('图片尺寸范围 128–4096，采样数 1–256')
    a.out = a.out.expanduser().resolve()
    if a.out.exists() and (not a.out.is_dir() or any(a.out.iterdir())):
        p.error('请选择空目录，避免覆盖已有作品')
    return a


def srgb(hex_code):
    def linear(s):
        c = int(s, 16) / 255
        return c / 12.92 if c < .04045 else ((c + .055) / 1.055) ** 2.4
    return tuple(linear(hex_code[i:i+2]) for i in (1, 3, 5))


def material(name, rgb, gain=1, rough=.42, metal=0, knit=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    color = tuple(min(1, v*gain) for v in rgb) + (1,)
    mat.diffuse_color = color
    tree = mat.node_tree
    shader = tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = color
    shader.inputs['Roughness'].default_value = rough
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Specular IOR Level'].default_value = .29
    if knit:
        # Two interlocking ribs, staggered pores and fine strands. Seamless
        # repetitions along explicit UVs follow each curved cushion's surface.
        size = 128
        pixels = array('f')
        relief = []
        def gamma(x):
            return 12.92*x if x < .0031308 else 1.055*x**(1/2.4)-.055
        for j in range(size):
            v = 2*j/size
            for i in range(size):
                u = 2*i/size
                dv = (v+.5) % 1-.5
                du = (u+.5*int(v+.5)+.5) % 1-.5
                r = (du/.251)**2 + (dv/.354)**2
                weave = .87 + .18*cos(tau*(2*u+v)) + .16*cos(tau*(2*u-v))
                glint = .055*cos(tau*(9*u + 2*v + .12*sin(tau*v)))
                shade = (.04+.96*(1-exp(-r*r*.88))) * (weave+glint)
                relief.append(shade)
                pixels.extend([gamma(min(1,c*shade)) for c in color[:3]]+[1])
        img = bpy.data.images.new(name+' · knit', width=size, height=size, alpha=False)
        img.pixels.foreach_set(pixels)
        img.update()
        img.pack()
        tex = tree.nodes.new('ShaderNodeTexImage')
        tex.image = img
        tex.location = (-680, 320)
        normal = array('f')
        def sample(x,y):
            return relief[(x%size)+size*(y%size)]
        for j in range(size):
            for i in range(size):
                x = (sample(i-1,j)-sample(i+1,j))*1.8
                y = (sample(i,j-1)-sample(i,j+1))*1.8
                g = .5/sqrt(x*x+y*y+1)
                normal.extend([.5+x*g,.5+y*g,.5+g,1])
        nm = bpy.data.images.new(name+' · relief',width=size,height=size,alpha=False)
        nm.colorspace_settings.name='Non-Color'
        nm.pixels.foreach_set(normal)
        nm.update()
        nm.pack()
        nt = tree.nodes.new('ShaderNodeTexImage')
        nt.image = nm
        nt.location = (-680,0)
        bump = tree.nodes.new('ShaderNodeNormalMap')
        bump.location = (-310, 0)
        tree.links.new(tex.outputs['Color'], shader.inputs['Base Color'])
        tree.links.new(nt.outputs['Color'], bump.inputs['Color'])
        tree.links.new(bump.outputs['Normal'], shader.inputs['Normal'])
        shader.inputs['Sheen Weight'].default_value = .032
        shader.inputs['Sheen Tint'].default_value = color
    return mat


def palette(rgb):
    return {
        'shell': material('Satin polymer', rgb, 1, .51, .12),
        'cap': material('Soft satin lid', rgb, 1.08, .48, .16),
        'arm': material('Powder coated arch', rgb, .81, .45, .31),
        'key': material('Control surfaces', rgb, 1.29, .37, .1),
        'cord': material('Silicone sleeve', rgb, .65, .52),
        'fabric': material('Spacer knit', rgb, 1.08, .83, knit=True),
        'weave': material('Headband weave', rgb, .52, .74, knit=True),
        'welt': material('Piping', rgb, .42, .73),
        'felt': material('Acoustic screen', (.006,.007,.008), 1, .92),
        'gasket': material('Recess', (.004,.006,.006), 1, .58),
        'steel': material('Hinge fasteners', (.22,.255,.24), 1, .28, .85),
        'rim': material('Port liner', (.11,.135,.124), 1, .31, .62),
    }


def assembly(name, parent=None):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = .09
    obj.parent = parent
    bpy.context.scene.collection.objects.link(obj)
    return obj


def grid(name, paint, rings, parent, wrap=False, closed=False, uv=None):
    """Sweep ordered sections. Loop UVs avoid discontinuities on both seams."""
    n, m = len(rings), len(rings[0])
    verts = [v for ring in rings for v in ring]
    faces, coords = [], []
    for i in range(n if wrap else n-1):
        k = (i+1) % n
        for j in range(m if closed else m-1):
            h = (j+1) % m
            faces.append((i*m+j, k*m+j, k*m+h, i*m+h))
            if uv:
                u, v = uv
                coords.extend(((u[i],v[j]),(u[i+1],v[j]),(u[i+1],v[j+1]),(u[i],v[j+1])))
    smooth = len(faces)
    if not closed:
        faces.extend((tuple(i*m for i in reversed(range(n))),tuple(i*m+m-1 for i in range(n))))
    if not wrap:
        faces.extend((tuple(range(m)),tuple(range(n*m-1,n*m-m-1,-1))))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mats[paint])
    for poly in mesh.polygons:
        poly.use_smooth = poly.index < smooth
    if uv:
        layer = mesh.uv_layers.new(name='Knit UV')
        for loop, pair in zip(layer.data, coords):
            loop.uv = pair
    # Mirrored geometry needs positive winding, including under GLB export.
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(mesh)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def powered(x, p):
    return copysign(abs(x)**p, x)


def section(x, y, power, count=32):
    return [(x*powered(cos(tau*i/count), power), y*powered(sin(tau*i/count), power))
            for i in range(count)]


def lengths(path, repeats=None):
    dist = [0.]
    for a,b in zip(path, path[1:]):
        dist.append(dist[-1]+(Vector(a)-Vector(b)).length)
    return [v*(repeats or 1)/dist[-1] for v in dist]


def loft(name, paint, rows, parent, repeats=None):
    uv = None
    if repeats:
        center = rows[len(rows)//2]
        uv = (lengths([ring[0] for ring in rows],repeats[0]),
              lengths(center+[center[0]],repeats[1]))
    return grid(name,paint,rows,parent,closed=True,uv=uv)


def rail(name, paint, points, halfdepth, halfwidth, parent, power=.42):
    rows = []
    for i,(x,y,z) in enumerate(points):
        p, q = points[max(i-1,0)], points[min(i+1,len(points)-1)]
        a = atan2(q[2]-p[2],q[0]-p[0])
        rows.append([(x-d*sin(a),y+w,z+d*cos(a)) for d,w in section(halfdepth,halfwidth,power)])
    return loft(name,paint,rows,parent)


def curve(points, steps=24):
    a,b,c,d = map(Vector,points)
    return [tuple(a*(1-t)**3+b*(3*t*(1-t)**2)+c*(3*t*t*(1-t))+d*t**3)
            for t in (i/steps for i in range(steps+1))]


def oval(name, paint, origin, normal, u, width, height, depth, parent,
         power=1, count=48, rim=.13):
    """Small rounded control, fastener, port insert or recessed bezel."""
    axis = Vector(normal).normalized()
    u = Vector(u).normalized()
    v = axis.cross(u)
    origin = Vector(origin)
    steps = ((0,.91),(.08,.98),(.19,1),(.71,1),(.9,1-rim*.24),
             (.979,1-rim*.62),(1,1-rim),(1,.81*(1-rim)))
    rows = [[tuple(origin+axis*(depth*z)+r*(u*x+v*y)) for z,r in steps]
            for x,y in section(width/2,height/2,power,count)]
    return grid(name,paint,rows,parent,wrap=True)


def band(parent):
    # Two separately editable textiles joined along a raised stitched welt.
    top = assembly('01 · Crown',parent)
    def arc(t,d,y):
        return ((1.535+d)*sin(t),y,.18+(1.535+d)*cos(t))
    def strip(name, paint, d0, h, w, exponent, repeats, shift=0, extent=80):
        profile = section(h,w,exponent,48)
        angles = [radians(extent*(i/72-1)) for i in range(145)]
        loft(name,paint,[[arc(t,d+d0,y+shift) for d,y in profile] for t in angles],top,repeats)
    strip('Woven outer backing','weave',.126,.082,.326,.48,(48,9))
    strip('Padded inner arch','fabric',-.059,.156,.312,.72,(41,11))
    for sign in [-1,1]:
        strip('Edge binding','welt',.071,.019,.020,1,None,sign*.309)
    for s in (-1,1):
        # Radiused ferrules and an inset edge on the inner slide.
        for name,paint,t0,t1,h,w in [('End trim','gasket',78.6,79.7,.195,.328),
                                      ('Collar','arm',79.3,85.8,.201,.335),
                                      ('Slide seat','welt',85.6,86.3,.161,.270)]:
            rows = []
            for u,g in ((0,.91),(.04,.98),(.10,1),(.90,1),(.96,.985),(1,.92)):
                t = s*radians(t0+(t1-t0)*u)
                rows.append([arc(t,d,y) for d,y in section(h*g,w*g,.56)])
            loft(name,paint,rows,top)


def cup(side, parent):
    right = side == 1
    group = assembly('03 · Right cup · controls' if right else '02 · Left cup',parent)
    # The inner face leans towards the centre, following the relaxed pose.
    a = radians(29)
    axis = Vector((side*cos(a),0,-sin(a)))
    up = Vector((side*sin(a),0,cos(a)))
    across = Vector((0,1,0))
    origin = Vector((side*1.12,0,-1.057))
    def p(d,y,z):
        return origin+axis*d+across*y+up*z
    def shell(name, paint, profile, power=.9, closed=False, knitted=False):
        rings = [[tuple(p(d, ry*y, rz*z)) for d,ry,rz in profile]
                 for y,z in section(1,1,power,144)]
        uv = None
        if knitted:
            c = rings[0]
            uv = (lengths([r[0] for r in rings]+[c[0]],46), lengths(c+[c[0]],14))
        return grid(name,paint,rings,group,wrap=True,closed=closed,uv=uv)
    shell('Contoured cushion','fabric',[
        (-.222,.716,.910),(-.240,.753,.952),(-.286,.784,.979),(-.345,.794,.987),
        (-.474,.786,.979),(-.573,.766,.957),(-.638,.735,.924),(-.679,.700,.887),
        (-.706,.658,.843),(-.718,.605,.790),(-.715,.555,.727),(-.691,.506,.674),
        (-.651,.465,.634),(-.59,.434,.601),(-.480,.413,.577),(-.315,.398,.555),
        (-.249,.417,.576),(-.219,.466,.632)],.916,True,True)
    shell('Acoustic cloth','felt',[(-.30,.398,.564),(-.295,.435,.590),(-.217,.51,.656)])
    shell('Cushion piping','welt',[(-.259,.757,.956),(-.247,.767,.963),(-.225,.771,.964),
                                  (-.220,.754,.950)])
    shell('Earcup frame','shell',[
        (-.229,.714,.915),(-.224,.767,.960),(-.212,.787,.977),(-.190,.794,.985),
        (-.015,.791,.974),(.033,.782,.963),(.06,.763,.941),(.076,.735,.910),
        (.081,.677,.865),(.081,.578,.797)])
    shell('Service seam','gasket',[(.074,.565,.770),(.084,.595,.805),(.119,.592,.804),(.138,.554,.781)],.865)
    shell('Driver housing','shell',[(.108,.541,.764),(.117,.565,.783),(.152,.573,.799),
                                     (.302,.564,.787),(.355,.551,.778),(.369,.538,.763)],.86)
    shell('Detachable lid seam','welt',[(.365,.533,.755),(.372,.543,.767),(.383,.534,.754)],.855)
    shell('Rounded lid','cap',[(.378,.522,.748),(.385,.539,.762),(.402,.536,.756),
                              (.428,.521,.741),(.449,.497,.713),(.462,.455,.655),
                              (.471,.364,.532),(.475,.232,.347),(.476,.10,.16)],.86)
    # Mic slit on the face. The front is intentionally free of lettering.
    slit = p(.457,-.293,.460)
    oval('Microphone opening','gasket',slit,axis,across*.60+up*.80,.102,.036,.016,group,.82)
    if right:
        # Capsule switch, joystick and status aperture on the right perimeter.
        def button(label,z,w,h,power,depth):
            y = -.568*(1-(abs(z)/.795)**(2/.86))**(.86/2)
            n = (-across+up*(.70*z)).normalized()
            loc = p(.235,y,z)-n*.011
            oval(label+' recess','gasket',loc,n,axis,w+.018,h+.018,.019,group,power)
            oval(label,'key',loc+n*.009,n,axis,w,h,depth,group,power)
        button('Mode key',.034,.094,.277,.69,.036)
        button('Joystick',-.364,.149,.149,1,.062)
        button('Status aperture',-.181,.018,.018,1,.009)
        for y in (-.192,.192):
            oval('Microphone port','gasket',p(.238,y,-.764),-up,axis,.021,.021,.011,group)
        for label,paint,w,h,z in [('USB-C surround','rim',.205,.085,.791),
                                   ('USB-C opening','gasket',.183,.067,.799),
                                   ('USB-C contact','steel',.103,.014,.802)]:
            oval(label,paint,p(.235,0,-z),-up,across,w,h,.009,group,.68)


def hinge(side, parent):
    group = assembly(('05 · Right' if side>0 else '04 · Left')+' slider',parent)
    def pt(x,z,y=0):
        return (x*side,y,z)
    def stem(name,paint,top,bottom,h,w):
        rows=[]
        for u,g in [(0,.90),(.026,.98),(.064,1),(.94,1),(.985,.97),(1,.89)]:
            x = 1.536+.018*u
            z = top+(bottom-top)*u
            rows.append([pt(x+d,z,y) for d,y in section(h*g,w*g,.4)])
        loft(name,paint,rows,group)
    stem('Sliding stem','arm',.342,-.066,.102,.214)
    stem('Slide parting line','gasket',-.042,-.068,.098,.209)
    for y in [-.165,.165]:
        path = curve([pt(1.554,-.053,y),pt(1.561,-.262,y),pt(1.534,-.486,y),pt(1.427,-.650,y)])
        rail('Open fork','arm',path,.084,.047,group,.55)
    rail('Fork bridge','arm',[pt(1.553,-.058),pt(1.553,-.109)],.085,.203,group)
    path = curve([pt(1.523,-.232),pt(1.488,-.359),pt(1.447,-.465),pt(1.403,-.611)])
    rail('Pivot tongue','shell',path,.073,.096,group,.52)
    oval('Pivot cylinder','arm',pt(1.541,-.236,-.126),(0,1,0),(1,0,0),.18,.18,.252,group)
    for s in [-1,1]:
        n=(0,s,0)
        for name,paint,y,w,count in [('Pivot inset','gasket',.207,.088,40),
                                      ('Pivot screw','steel',.213,.063,40),
                                      ('Hex recess','gasket',.22,.025,6)]:
            oval(name,paint,pt(1.541,-.236,s*y),n,(1,0,0),w,w,.009,group,count=count)
    lead = curve([pt(1.386,.388),pt(1.345,.226),pt(1.145,.164),pt(1.16,.039)])
    lead += curve([pt(1.16,.039),pt(1.172,-.073),pt(1.355,-.176),pt(1.530,-.255)])[1:]
    rail('Flexible lead','cord',lead,.033,.037,group,.91)
    rail('Cable gland','welt',[pt(1.382,.389),pt(1.353,.303)],.051,.062,group,.75)


def studio(args):
    scene = bpy.context.scene
    scene.unit_settings.system = 'NONE'
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 3
    scene.cycles.samples = args.samples
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.world = bpy.data.worlds.new('Cool softbox')
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (.81,.9,1,1)
    bg.inputs['Strength'].default_value = .26
    def soft(name, pos, size, energy, tint):
        light = bpy.data.lights.new(name,'AREA')
        light.shape = 'RECTANGLE'
        light.size, light.size_y = size
        light.energy = energy
        light.color = tint
        lamp = bpy.data.objects.new(name,light)
        scene.collection.objects.link(lamp)
        lamp.location = pos
        lamp.rotation_euler = (-lamp.location).to_track_quat('-Z','Y').to_euler()
    soft('High softbox',(-4.9,-4.6,4.6),(4.8,6.85),870,(1,.967,.884))
    soft('Portrait fill',(3.5,-5.2,.8),(3.4,6.6),346,(.92,1,1))
    soft('Long edge',(4,2.8,1.15),(1.08,5.0),730,(.77,.93,1))
    soft('Silk overhead',(-.85,.85,6.5),(3.8,2.7),512,(.88,.94,1))
    soft('Low kicker',(-3.7,2.8,-1.84),(2.58,3.75),214,(1,.93,.83))
    soft('Reflector',(.5,-1.74,-4.92),(4.5,2.8),133,(.85,.93,1))
    lens = bpy.data.cameras.new('Portrait')
    lens.type = 'ORTHO'
    lens.ortho_scale = 4.53
    camera = bpy.data.objects.new('Camera',lens)
    scene.collection.objects.link(camera)
    camera.location = (0,-12,-1.62)
    camera.rotation_euler = (-camera.location).to_track_quat('-Z','Y').to_euler()
    scene.camera = camera
    return scene


def build(args):
    global mats
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = studio(args)
    mats = palette(srgb(args.color))
    root = assembly('Over-ear headphones · proportional study')
    root['description'] = 'Photo-based appearance study. Relative proportions only. No measured dimensions.'
    band(root)
    for side in (-1,1):
        cup(side,root)
        hinge(side,root)
    start = radians(-43)
    root.rotation_euler.z = start
    bpy.context.view_layer.update()
    out = args.out
    out.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out/'product.glb'), export_format='GLB',
                              export_yup=True,export_apply=True,export_animations=False,
                              export_cameras=False,export_lights=False)
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == 'VIEW_3D':
            view=area.spaces.active
            view.overlay.show_overlays=False
            view.region_3d.view_perspective='CAMERA'
            view.shading.color_type='MATERIAL'
    bpy.context.preferences.filepaths.save_version=0
    scene.render.filepath='//front.png'
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'product.blend'),compress=True)
    def render(path):
        scene.render.filepath=str(path)
        bpy.ops.render.render(write_still=True)
    render(out/'front.png')
    if args.frames:
        (out/'frames').mkdir()
        shutil.copyfile(out/'front.png',out/'frames'/'0001.png')
        for i in range(1,args.frames):
            root.rotation_euler.z=start+tau*i/args.frames
            bpy.context.view_layer.update()
            render(out/'frames'/f'{i+1:04d}.png')
    recipe=dict(template='headphones',color=args.color,frames=args.frames,size=args.size,
                samples=args.samples,unit='relative',blender=bpy.app.version_string,
                note='按商品图比例制作的头戴式耳机外观示意。未实测尺寸，未添加商标，结构和色彩以实物为准。',
                parts=['头梁','软垫','滑动铰链','耳罩','螺丝','按键','接口'],
                heroAngle=-43,transparent=True)
    (out/'recipe.json').write_text(json.dumps(recipe,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Saved',out,flush=True)


if __name__=='__main__':
    opts = parse(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
    try:
        import bpy
        from mathutils import Vector
    except ImportError as exc:
        raise SystemExit('需要 Blender 或已安装 bpy 的 Python 环境。') from exc
    build(opts)
