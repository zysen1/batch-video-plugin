"""Build a labelled package and render transparent product stills with Blender."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='New or empty output directory')
    parser.add_argument('--template', choices=('can', 'bottle', 'box'), default='can')
    parser.add_argument('--width', type=float, help='Width or diameter in mm')
    parser.add_argument('--depth', type=float, default=45, help='Carton depth in mm')
    parser.add_argument('--height', type=float, help='Overall height in mm')
    parser.add_argument('--color', default='#F8EAD0', help='Body colour in sRGB #RRGGBB')
    parser.add_argument('--brand', default='', help='Typeset when no label is supplied')
    parser.add_argument('--label', type=Path, help='PNG/JPEG front artwork, transparent PNG supported')
    parser.add_argument('--wrap', action='store_true', help='Map a full print sheet around the cylinder')
    parser.add_argument('--size', type=int, default=720, help='Square PNG dimensions in pixels')
    parser.add_argument('--samples', type=int, default=8, help='Cycles samples per pixel')
    parser.add_argument('--frames', type=int, default=0, help='Number of frames for one complete spin')
    parser.add_argument('--roll', type=float, default=0, help='Optional camera roll in degrees for the spin')
    args = parser.parse_args(argv)
    default_w, default_h = {'can': (58, 148), 'bottle': (68, 192), 'box': (90, 150)}[args.template]
    args.width = default_w if args.width is None else args.width
    args.height = default_h if args.height is None else args.height
    if not (10 <= args.width <= 800 and 20 <= args.height <= 1200 and 5 <= args.depth <= 800):
        parser.error('宽度范围 10–800 mm，高度 20–1200 mm，厚度 5–800 mm')
    if not (128 <= args.size <= 4096 and 1 <= args.samples <= 256 and -30 <= args.roll <= 30):
        parser.error('图片尺寸 128–4096 px，采样数 1–256，旋转倾角 ±30°')
    if not (args.frames == 0 or 2 <= args.frames <= 360):
        parser.error('不需要转台序列时请设为 0，生成时选择 2–360 帧')
    if not re.fullmatch('#[0-9A-Fa-f]{6}', args.color):
        parser.error('请输入 #RRGGBB 格式的颜色')
    args.brand = args.brand.strip()
    if len(args.brand) > 48 or not args.brand.isprintable():
        parser.error('品牌名最多 48 个可打印字符')
    if args.wrap and (not args.label or args.template == 'box'):
        parser.error('整圈贴标需要罐或瓶的完整标签文件')
    if args.label:
        args.label = args.label.expanduser().resolve()
        if not args.label.is_file() or args.label.suffix.lower() not in ('.jpg', '.jpeg', '.png'):
            parser.error('请选择 PNG、JPG 或 JPEG 格式的标签文件')
    args.out = args.out.expanduser().resolve()
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        parser.error('请使用空白目录，避免覆盖已有作品')
    return args


def run_blender(argv):
    script = str(Path(__file__).resolve())
    py = os.environ.get('VELA_PYTHON')
    blender = os.environ.get('BLENDER') or shutil.which('blender')
    app = Path('/Applications/Blender.app/Contents/MacOS/Blender')
    cache = Path.home() / '.cache' / 'vela-blender' / 'env' / 'bin' / 'python'
    if py:
        cmd = [py, script]
    elif blender or app.is_file():
        cmd = [blender or str(app), '--background', '--factory-startup', '--python-exit-code',
               '1', '--python', script, '--']
    elif cache.is_file():
        cmd = [str(cache), script]
    else:
        raise SystemExit('需要 Blender 或 bpy 4.5，请在安装后重试。')
    if os.environ.get('_MERCHANT_RELAUNCHED'):
        raise SystemExit('所选 Python 环境没有 bpy，请核对 VELA_PYTHON。')
    os.execvpe(cmd[0], cmd + argv, dict(os.environ, _MERCHANT_RELAUNCHED='1'))


def rgb(hex_code):
    def linear(x):
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
    return tuple(linear(int(hex_code[i:i + 2], 16) / 255) for i in (1, 3, 5)) + (1,)


def material(name, color, metal=0, rough=.36):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = rgb(color)
    shader = m.node_tree.nodes['Principled BSDF']
    shader.inputs['Base Color'].default_value = m.diffuse_color
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = rough
    return m


def mesh(name, verts, faces, paint, smooth=True):
    m = bpy.data.meshes.new(name)
    m.from_pydata(verts, [], faces)
    m.materials.append(paint)
    m.update()
    if smooth:
        m.polygons.foreach_set('use_smooth', [True] * len(m.polygons))
    obj = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = root
    return obj


def lathe(name, profile, paint, n=144, stretch=1, offset=0, ring=False):
    # Each point is a fraction of body radius and total height. Units in the
    # saved scene and GLB are metres. Profiles run from underside to top.
    verts = [(r * radius * math.sin(i * math.tau / n),
              (offset - stretch * r * math.cos(i * math.tau / n)) * radius,
              (z - .5) * height) for r, z in profile for i in range(n)]
    faces = []
    for j in range(len(profile) if ring else len(profile) - 1):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            faces.append((a, b, (b+n) % len(verts), (a+n) % len(verts)))
    if ring:
        return mesh(name, verts, faces, paint)
    for j, direction in ((0, -1), (len(profile) - 1, 1)):
        faces.append(tuple(range(j * n, (j + 1) * n))[::direction])
    obj = mesh(name, verts, faces, paint)
    for face in obj.data.polygons[-2:]:
        face.use_smooth = False
    return obj


def block(name, xyz, dims, bevel, paint):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
    o = bpy.context.object
    o.name = name
    o.parent = root
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(paint)
    edge = o.modifiers.new('Roundover', 'BEVEL')
    edge.width = bevel
    edge.segments = 4
    edge.harden_normals = True


def can():
    metal = material('Rolled aluminium', '#D0D6DE', .89, .22)
    score = material('Score line', '#46505B', .78, .31)
    tab = material('Pull tab', '#BFCBD5', .85, .26)
    lathe('Domed bottom', [(.19,.029), (.65,.015), (.77,.002), (.79,0),
          (.824,0), (.84,.003), (.854,.009), (.87,.021), (.90,.026), (.85,.028)], metal)
    lathe('Printed shell', [(.84,.018), (.88,.018), (.902,.021), (.966,.034), (.988,.042),
          (.998,.052), (1,.061), (1,.07), (1,.909), (1,.920), (.997,.927), (.987,.934),
          (.971,.941), (.889,.961), (.872,.968), (.866,.975), (.864,.986), (.78,.986)], coat, 256)
    lathe('Rolled rim', [(.831,.977), (.86,.977), (.886,.978), (.898,.980),
          (.903,.985), (.903,.995), (.899,.997), (.888,.9995), (.875,1), (.865,1),
          (.851,.999), (.84,.997), (.837,.994), (.837,.989), (.83,.985), (.81,.984),
          (.8,.984), (.795,.987), (.758,.988), (.73,.988)], metal)
    lathe('Opening', [(.285,.9877), (.285,.9885), (.27,.9886)], score, 72, .87, -.35)
    lathe('Tear panel', [(.274,.9884), (.267,.989), (.26,.989)], metal, 72, .87, -.35)
    # An open oval with a return flange for the finger hole.
    profile = [(.145,.991), (.208,.991), (.22,.992), (.223,.994), (.215,.995),
               (.197,.996), (.161,.996), (.148,.995), (.143,.994)]
    lathe('Ring pull', profile, tab, 80, 1.29, .296, ring=True)
    block('Lever', (0, -.013*radius, .4925*height), (.40*radius, .39*radius, .0045*height),
          .0019*height, tab)
    lathe('Rivet', [(.075,.988), (.075,.995), (.055,.997), (.035,.997)], metal, 64)
    return .065, .915


def bottle():
    cap = material('Cap | graphite', '#263445', .07, .33)
    collar = material('Brushed collar', '#C9AC77', .73, .26)
    lathe('Bottle', [(.6,.013), (.79,.001), (.83,0), (.89,.001), (.945,.006),
          (.975,.013), (.994,.025), (1,.042), (1,.055), (1,.669), (.998,.69), (.981,.712),
          (.945,.731), (.872,.748), (.767,.761), (.52,.777), (.46,.785), (.435,.795),
          (.43,.802), (.43,.85)], coat, 224)
    lathe('Neck', [(.43,.798), (.529,.798), (.545,.802), (.545,.82), (.535,.824),
          (.491,.824)], collar)
    lathe('Closure', [(.51,.823), (.545,.824), (.57,.829), (.57,.987), (.562,.993),
          (.538,.998), (.499,1), (.413,1)], cap)
    # Real flutes, distinct in edge lighting and in the exported mesh.
    n = 72
    verts = []
    for z, size in ((.837,.57), (.841,.581), (.978,.581), (.982,.57)):
        for i in range(n*4):
            a = math.tau*i/(4*n)
            r = (size if i%4 in (1,2) else .569)*radius
            verts.append((r*math.sin(a), -r*math.cos(a), (z-.5)*height))
    faces = []
    for j in range(3):
        for i in range(4*n):
            a, b = j*4*n + i, j*4*n + (i+1)%(4*n)
            faces.append((a,b,b+4*n,a+4*n))
    mesh('Knurling', verts, faces, cap)
    return .063, .663


def box():
    edge = min(width, depth, height) * .018
    lip = min(edge*.59, height*.005)
    block('Carton', (0,0,0), (width,depth,height-2*lip), edge, coat)
    for side, name in ((1,'Top flap'), (-1,'Bottom flap')):
        block(name, (0,0,side*(height-lip)*.5), (width*.997,depth*.995,lip), lip*.43, coat)
    block('Fold seam', (.39*width,.5*depth,0), (.16*width,lip*.35,height*.979), lip*.15, coat)
    return .018, .982


def map_point(x, y):
    if args.template == 'box':
        return x, -depth*.501, y
    theta = x/radius
    return radius*1.001*math.sin(theta), -radius*1.001*math.cos(theta), y


def artwork(z0, z1):
    pic = bpy.data.images.load(str(args.label))
    w, h = pic.size
    if not (w and h):
        raise ValueError('无法解码标签图片，请另存为普通 PNG 或 JPEG 后重试')
    pic.pack()
    sticker = material('Artwork', '#FFFFFF', .11 if args.template=='can' else 0, .32)
    tree = sticker.node_tree
    tex = tree.nodes.new('ShaderNodeTexImage')
    tex.image = pic
    tree.nodes.active = tex
    tex.location = (-500,200)
    shader = tree.nodes.get('Principled BSDF')
    tree.links.new(tex.outputs['Color'], shader.inputs['Base Color'])
    if pic.channels == 4 and args.label.suffix.lower() == '.png':
        tree.links.new(tex.outputs['Alpha'], shader.inputs['Alpha'])
        sticker.surface_render_method = 'DITHERED'
    max_w = width*.961 if args.template=='box' else radius*2.38
    sheet_h = (z1-z0)*height
    if args.wrap:
        sheet_w = math.tau*radius
    else:
        sheet_h = min(sheet_h, max_w*h/w)
        sheet_w = sheet_h*w/h
    cz = (z0+z1-1)*height*.5
    n = 1 if args.template=='box' else 256
    verts = [map_point((i/n-.5)*sheet_w, cz+(j-.5)*sheet_h)
             for i in range(n+1) for j in range(2)]
    faces = [(i,i+2,i+3,i+1) for i in range(0,2*n,2)]
    surface = mesh('Print | '+args.label.name, verts, faces, sticker)
    uv = surface.data.uv_layers.new()
    for loop in surface.data.loops:
        i, j = divmod(loop.vertex_index, 2)
        uv.data[loop.index].uv = i/n, j


def lettering(z0,z1):
    import bmesh
    curve = bpy.data.curves.new('Brand','FONT')
    if not args.brand.isascii():
        fonts = [os.environ.get('VELA_FONT'), '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
                 'C:/Windows/Fonts/msyh.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
        path = next((f for f in fonts if f and Path(f).is_file()), None)
        if not path:
            raise ValueError('请用 VELA_FONT 指定支持品牌文字的字体文件，或提供品牌 PNG。')
        curve.font = bpy.data.fonts.load(path)
    curve.body = args.brand
    curve.space_character = 1.07
    curve.align_x = curve.align_y = 'CENTER'
    o = bpy.data.objects.new('Brand',curve)
    bpy.context.scene.collection.objects.link(o)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.convert(target='MESH')
    o.parent = root
    o.data.materials.append(material('Ink', '#112848' if sum(rgb(args.color)[:3])>.71 else '#FFF4E1'))
    bm = bmesh.new()
    bm.from_mesh(o.data)
    if not bm.faces:
        raise ValueError('当前字体无法生成品牌字，请使用 PNG 标志。')
    scale = min(width*.87/max(o.dimensions.x, .001), height*.14/max(o.dimensions.y, .001))
    for v in bm.verts:
        v.co *= scale
    if args.template != 'box':
        for _ in range(8):
            edges = [e for e in bm.edges if abs(e.verts[1].co.x-e.verts[0].co.x) > radius*.064]
            if not edges:
                break
            bmesh.ops.subdivide_edges(bm, edges=edges, cuts=1, use_grid_fill=True)
            bmesh.ops.triangulate(bm,faces=list(bm.faces))
    for v in bm.verts:
        v.co = map_point(v.co.x, v.co.y+(z0+(z1-z0)*.58-.5)*height)
    bm.to_mesh(o.data)
    bm.free()


def studio():
    from mathutils import Vector
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    # Reuse the immutable meshes and packed print for all turntable views.
    scene.render.use_persistent_data = True
    scene.cycles.samples = args.samples
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.world = bpy.data.worlds.new('Studio')
    scene.world.use_nodes = True
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .29
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.86,.91,1,1)
    span = max(width,depth,height)
    def light(name, xyz, wh, energy, color):
        lamp = bpy.data.lights.new(name,'AREA')
        lamp.shape = 'RECTANGLE'
        lamp.size, lamp.size_y = wh[0]*span, wh[1]*span
        lamp.energy, lamp.color = energy*span*span, color
        o = bpy.data.objects.new(name,lamp)
        scene.collection.objects.link(o)
        o.location = Vector(xyz)*span
        o.rotation_euler = (-o.location).to_track_quat('-Z','Y').to_euler()
    light('Key',(-1.16,-1.2,.8),(.88,2.14),59,(1,.958,.904))
    light('Fill',(.8,-1.6,.17),(1.54,2),20,(.91,.94,1))
    light('Strip',(1.12,.77,.19),(.49,2.16),57,(.84,.92,1))
    light('Crown',(.02,.51,1.8),(1.7,1.03),49,(1,.963,.931))
    light('Edge',(-.73,.64,-.13),(.31,1.78),28,(1,.91,.78))
    lens = bpy.data.cameras.new('Studio')
    lens.type = 'ORTHO'
    lens.clip_start = .001
    camera = bpy.data.objects.new('Camera',lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    return scene


def position(scene, yaw, elevation, roll=0, spin=False):
    from mathutils import Vector, Quaternion
    cam = scene.camera
    tilt = math.radians(elevation)
    angle = math.radians(roll)
    wide = math.hypot(width,depth) if args.template=='box' else width
    span = max(height,width,depth)
    cam.location = Vector((0,-math.cos(tilt),math.sin(tilt)))*span*4
    cam.rotation_mode = 'QUATERNION'
    cam.rotation_quaternion = (-cam.location).to_track_quat('-Z','Y') @ Quaternion((0,0,1),angle)
    root.rotation_euler.z = yaw
    # Constant framing for a full spin, even for a deep carton.
    if not spin and args.template=='box':
        wide = abs(width*math.cos(yaw))+abs(depth*math.sin(yaw))
    tall = height*math.cos(tilt)+math.hypot(width,depth)*math.sin(tilt)
    co, si = abs(math.cos(angle)), abs(math.sin(angle))
    cam.data.ortho_scale = 1.075*max(tall*co+wide*si,wide*co+tall*si)
    bpy.context.view_layer.update()


def render(scene,path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def build():
    global root, coat
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = 'METRIC'
    bpy.context.scene.unit_settings.length_unit = 'MILLIMETERS'
    root = bpy.data.objects.new(args.template+' '+args.brand,None)
    root.empty_display_size = .01
    bpy.context.scene.collection.objects.link(root)
    coat = material('Finish '+args.color,args.color,.13 if args.template=='can' else .01,
                    .58 if args.template=='box' else .31)
    bounds = {'can':can,'box':box,'bottle':bottle}[args.template]()
    if args.label:
        artwork(*bounds)
    elif args.brand:
        lettering(*bounds)
    out = args.out
    out.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out/'product.glb'), export_format='GLB', export_yup=True,
                             export_apply=True, export_animations=False)
    scene = studio()
    position(scene,0,5)
    # Make the product visible immediately when the project is opened.
    screen = bpy.context.screen
    for area in screen.areas if screen else []:
        if area.type == 'VIEW_3D':
            view = area.spaces.active
            view.overlay.show_overlays = False
            view.shading.color_type = 'TEXTURE' if args.label else 'MATERIAL'
            view.clip_start = .001
            view.region_3d.view_distance = max(width,depth,height)*2
            view.region_3d.view_perspective = 'CAMERA'
    bpy.context.preferences.filepaths.save_version = 0
    scene.render.filepath = '//front.png'
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'product.blend'),compress=True)
    for name,yaw,tilt in [('front',0,5),('angle',32,17),('back',180,7)]:
        position(scene,math.radians(yaw),tilt)
        render(scene,out/(name+'.png'))
    if args.frames:
        (out/'frames').mkdir()
        for i in range(args.frames):
            position(scene,math.tau*i/args.frames,10,args.roll,True)
            render(scene,out/'frames'/f'{i:04d}.png')
    info = {k:v for k,v in vars(args).items() if k not in ('out','label')}
    info.update(label=args.label.name if args.label else None, unit='mm', blender=bpy.app.version_string)
    if args.template!='box':
        info['depth'] = args.width
    (out/'recipe.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Saved product in',out,flush=True)


if __name__=='__main__':
    argv = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
    args = parse(argv)
    if importlib.util.find_spec('bpy') is None:
        run_blender(argv)
    import bpy
    width, height = args.width/1000, args.height/1000
    depth = args.depth/1000 if args.template=='box' else width
    radius = width/2
    build()
