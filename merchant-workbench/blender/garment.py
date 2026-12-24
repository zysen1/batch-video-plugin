"""An unbranded, proportion-only 3D study of a standing-collar knit fleece.

Use bpy 4.5 or Blender's background Python. No images, network or extra
packages are required. Geometry, UVs, heather yarn and hardware are generated.
"""
import argparse
import json
import os
from pathlib import Path
import random
import re
import shutil
import struct
import sys
import tempfile
import zlib
from math import asin, cos, exp, pi, sin, sqrt, tau

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'TBB_NUM_THREADS'):
    os.environ[key] = '3'


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True, type=Path, help='New or empty output folder')
    p.add_argument('--color', default='#85878a', help='Base yarn, #RRGGBB')
    p.add_argument('--frames', type=int, default=24, help='Turntable views, 0 for still only')
    p.add_argument('--size', type=int, default=512, help='Square render resolution')
    p.add_argument('--samples', type=int, default=2, help='Cycles CPU samples per pixel')
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    if not re.fullmatch(r'#[a-fA-F0-9]{6}', a.color):
        p.error('Use a hexadecimal color such as #85878a')
    if not (0 <= a.frames <= 180 and 128 <= a.size <= 2048 and 1 <= a.samples <= 128):
        p.error('Ranges: --frames 0–180, --size 128–2048, --samples 1–128')
    a.out = a.out.expanduser().resolve()
    if a.out.exists() and (not a.out.is_dir() or any(a.out.iterdir())):
        p.error('Choose a new or empty folder. Existing work is not overwritten.')
    return a


# Design coordinates have no physical calibration. The origin is at the
# middle of the garment, with the open front looking along negative Y.
SCALE = 1/330
def pt(x, y, z):
    return Vector((x, y, z-310))*SCALE


def ease(v):
    t = min(1., max(0., v))
    return t*t*(3-2*t)


def bell(x):
    return exp(-x*x)


def profile(data):
    # Hermite interpolation with zero slope at peaks prevents bulging cuffs.
    tangent = []
    for i, (x, y) in enumerate(data):
        a, b = data[max(0, i-1)]
        c, d = data[min(len(data)-1, i+1)]
        left = (y-b)/(x-a) if x != a else (d-y)/(c-x)
        right = (d-y)/(c-x) if x != c else left
        tangent.append(2*left*right/(left+right) if left*right > 0 else 0.)
    def value(t):
        if t <= data[0][0]:
            return data[0][1]
        for i, (x, y) in enumerate(data[1:]):
            if t <= x:
                a, b = data[i]
                r = (t-a)/(x-a)
                return b+(y-b)*ease(r)+(x-a)*r*(1-r)*((1-r)*tangent[i]-r*tangent[i+1])
        return data[-1][1]
    return value


def yarn(color):
    """Periodic mini-chevron knitted loops, marled strands and spun flecks."""
    rng = random.Random(2771)
    n = 384
    body = bytearray()
    tint = [int(color[i:i+2], 16) for i in (1, 3, 5)]
    thread = [rng.uniform(-13, 13) for _ in range(n)]
    row = [rng.uniform(-7, 7) for _ in range(n)]
    fiber = [rng.gauss(0, 1) for _ in range(n*n)]
    for y in range(n):
        body.append(0)
        for x in range(n):
            i = y*n+x
            loop = abs(((x+.27*sin(tau*y/16)) % 4)-2)
            knit = cos(x*pi/2)*10 + cos((y+loop*1.2)*pi/2)*9
            marl = .52*fiber[i] + .29*fiber[i-n] + .19*fiber[i-2*n]
            value = .64*(thread[x] + row[y] + knit + marl*62 + rng.uniform(-26, 26))
            for c in tint:
                body.append(max(5, min(248, round(c + value*(.56+.44*min(c/88, 1))))))
    def chunk(k, b):
        return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b))
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,2,0,0,0))+
           chunk(b'IDAT',zlib.compress(body,6))+chunk(b'IEND',b''))
    with tempfile.TemporaryDirectory(prefix='knit-') as tmp:
        path = Path(tmp)/'Marled-yarn.png'
        path.write_bytes(png)
        im = bpy.data.images.load(str(path), check_existing=False)
        im.filepath_raw = '//Marled-yarn.png'
        im.pack(data=png, data_len=len(png))
    return im


def material(name, color, rough=.72, metal=0., nap=.0, cloth=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    node = tree.nodes.get('Principled BSDF')
    rgb = tuple((int(color[i:i+2],16)/255)**2.2 for i in (1,3,5)) + (1.,)
    m.diffuse_color = rgb
    node.inputs['Base Color'].default_value = rgb
    node.inputs['Roughness'].default_value = rough
    node.inputs['Metallic'].default_value = metal
    node.inputs['Specular IOR Level'].default_value = .33
    node.inputs['Sheen Weight'].default_value = nap
    if cloth:
        tex = tree.nodes.new('ShaderNodeTexImage')
        tex.image = cloth
        tex.location = (-770, 100)
        bump = tree.nodes.new('ShaderNodeBump')
        bump.location = (-455, -180)
        bump.inputs['Strength'].default_value = .33
        bump.inputs['Distance'].default_value = .0017
        tree.links.new(tex.outputs['Color'],node.inputs['Base Color'])
        tree.links.new(tex.outputs['Color'],bump.inputs['Height'])
        tree.links.new(bump.outputs['Normal'],node.inputs['Normal'])
    return m


def geometry(name, verts, faces, mat, uvs=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    mesh.update()
    if smooth:
        mesh.polygons.foreach_set('use_smooth', [True]*len(faces))
    if uvs:
        uv = mesh.uv_layers.new(name='Knit')
        for loop in mesh.loops:
            uv.data[loop.index].uv = uvs[loop.vertex_index]
    obj = bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = stand
    return obj


def surface(name, nu, nv, position, mat, repeat=(1.,1.), reverse=False):
    verts, faces, uv = [], [], []
    for j in range(nv+1):
        for i in range(nu+1):
            u, v = i/nu, j/nv
            verts.append(position(u,v))
            uv.append((u*repeat[0], v*repeat[1]))
            if i<nu and j<nv:
                k = j*(nu+1)+i
                face = (k,k+1,k+nu+2,k+nu+1)
                faces.append(face[::-1] if reverse else face)
    return geometry(name,verts,faces,mat,uv)


def piping(name, points, radius, mat, flat=1., sides=7):
    # Swept, elliptical cross sections follow seams, welt edges and zip tape.
    path = list(points)
    vertices, faces = [], []
    prev = None
    for i, p in enumerate(path):
        axis = (path[min(i+1,len(path)-1)]-path[max(i-1,0)]).normalized()
        guide = prev or Vector((0,-1,0))
        if abs(axis.dot(guide)) > .985:
            guide = Vector((0,0,1)) if abs(axis.z)<.95 else Vector((1,0,0))
        wide = guide.cross(axis).normalized()
        thin = axis.cross(wide).normalized()
        prev = thin
        for j in range(sides):
            a = tau*j/sides
            vertices.append(p + SCALE*radius*(cos(a)*wide+flat*sin(a)*thin))
            if i:
                q = (i-1)*sides
                k, l = q+j,q+(j+1)%sides
                faces.append((k,l,l+sides,k+sides))
    faces.extend([tuple(reversed(range(sides))),tuple(range(len(vertices)-sides,len(vertices)))])
    return geometry(name,vertices,faces,mat)


def sliders(name, blocks, mat, bevel=0):
    # Merge teeth into a single mesh to keep the GLB practical.
    verts, faces = [], []
    for pos, w, d, h, lean in blocks:
        k=len(verts)
        for t in [-1,1]:
            for x,y in [(-1,-1),(1,-1),(1,1),(-1,1)]:
                u,z=x*w/2,t*h/2
                verts.append(pos+Vector((u*cos(lean)+z*sin(lean),y*d/2,z*cos(lean)-u*sin(lean)))*SCALE)
        faces.extend(tuple(k+i for i in f) for f in [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
    obj=geometry(name,verts,faces,mat,smooth=False)
    if bevel:
        mod=obj.modifiers.new('Soft bevel','BEVEL')
        mod.width=bevel*SCALE
        mod.segments=3
    return obj


width=profile([(0,184),(13,187),(62,184),(157,178),(216,176),(280,181),(387,188),
               (473,189),(515,185),(537,178),(549,162),(563,126),(576,84),(584,77),(634,69)])
depth=profile([(0,83),(14,88),(74,87),(170,94),(323,109),(402,113),
               (484,109),(530,99),(569,84),(585,76),(638,69)])
right=profile([(0,1.8),(446,1.8),(466,6),(495,19),(535,38),(560,55),(580,68),(635,91)])
left=profile([(0,1.8),(448,1.8),(482,8),(532,14),(586,7),(636,-4)])
drop=profile([(0,0),(450,0),(490,4),(535,23),(575,51),(635,85)])
# Tailored shape, not body measurements. Shell and collar are one surface.
def coat(side, angle, h, offset=0):
    w=width(h)
    edge=(right if side==1 else left)(h)
    k=min(edge/w,.80)
    a=angle+asin(k)*(1-angle/pi)**1.65
    front=max(0,cos(angle))
    opening=ease((h-445)/164)
    col=ease((h-527)/83)
    arc=sin(a)
    x=w*arc + (edge-k*w)*front**5
    y=-depth(h)*cos(a)
    z=h-drop(h)*front**3*(1. if side==1 else .46)
    z+= (4*sin(3*angle)+2*sin(8*angle+side*.5)-6*(1-cos(angle)))*bell(h/53)
    z+= (1.2*sin(angle*5)+1.2*cos(4*angle)-8*max(0,-cos(angle)))*col
    # A softly folded collar, with one edge turned out.
    if side==1:
        y+=front**5*col*(9-42*ease((h-558)/75))
        x+=front**6*6*bell((h-549)/31)
    else:
        y-=front**3*opening*6
    # Uneven fabric tension at the chest, hand pockets and waist.
    ripple=(2.9*sin(14*a+.009*h+side*.8)+1.2*sin(25*a-.013*h)+.8*sin(33*a+.018*h+side))
    ripple*=.33+.85*bell((h-88)/136)+.35*bell((h-407)/60)
    ripple+=3.7*sin(a*22+.07*h+side)*bell(h/44)
    ripple+=bell((x-136)/55)*bell((h-94)/64)*4.5*sin(.12*h+.12*x+side*1.6)
    ripple+=bell((x-163)/49)*bell((h-301)/83)*5.2*sin(.105*h-.175*x+side)
    ripple+=bell((x-90)/44)*bell((h-143)/125)*2.8*sin(.021*h+.11*x)
    ripple*=min(1,abs(sin(angle))*6)*(1-.77*col)
    # Reinforced welt tape limits the fabric stretch local to each pocket.
    ripple*=1-.91*bell((angle-.76)/.16)*bell(((h-134)/119)**3)
    ripple+=offset
    x+=ripple*sin(a)
    y-=ripple*cos(a)
    center=2.2*sin(h*.014)+1.1*sin(.035*h)-1.8
    return pt(center+side*x, y, z)


outer=profile([(-19,277),(-7,277),(9,279),(59,276),(113,280),(181,281),
               (211,280),(240,275),(303,261),(379,239),(460,215),(510,195),
               (530,182),(544,165),(554,148),(561,125)])
inner=profile([(-19,193),(-8,192),(18,189),(106,187),(164,181),(218,174),(290,166),
               (398,142),(490,113),(535,103),(561,97)])
sd=profile([(-19,43),(-6,43),(7,47),(75,48),(142,54),(208,57),(261,62),
            (355,68),(436,67),(488,60),(524,46),(538,35),(561,10)])
sy=profile([(-20,-51),(96,-32),(205,-4),(257,6),(367,7),(527,3),(561,0)])


def arm(side, a, h, offset=0):
    x0=inner(h)
    x1=outer(h)
    r=(x1-x0)/2
    # Elliptic cuffs follow the forearm. Folds concentrate near the elbow.
    wave=h+14*cos(a+.4)+10*sin(2*a+.2*side)
    wr=(sin(7*a+.015*h+side)*1.35+sin(11*a-.011*h)*.9+sin(4*a+.009*h)*1.45)
    wr+=bell((h-181)/64)*sin(.142*wave+side*.52)*(4.-2.*sin(a))
    wr+=bell((h-215)/45)*sin(.23*wave-.8)*(1.9-1.3*sin(a))
    wr+=bell((h-22)/23)*sin(.21*h+cos(a)*2)*2.1
    wr+=bell((h-371)/130)*sin(5*a+.019*h)*2.4
    wr*=ease((h+12)/32)*(1-ease((h-446)/90))
    wr+=offset
    x=(x0+x1)/2+sin(a)*(r+wr)
    y=sy(h)-(sd(h)+wr)*cos(a)
    z=h+(2*sin(a*3)+side*4.3*sin(a)+7*cos(a))*bell((h+16)/48)
    return pt(side*x,y,z)


def build_jacket():
    for side,tag in [(1,'Left'),(-1,'Right')]:
        rev=side<0
        # Thickness and inward-facing lining make openings real from every view.
        obj=surface(tag+' | continuous raglan panel',86,129,
                    lambda u,v:coat(side,pi*u,635*v),knit,(1.42,1.86),rev)
        obj.data.materials.append(lining)
        mod=obj.modifiers.new('Double-faced fleece','SOLIDIFY')
        mod.thickness=3.1*SCALE
        mod.material_offset=1
        mod.material_offset_rim=1
        # Full standing collar, inside band and rolled edge.
        surface(tag+' | brushed inner collar',75,21,
                lambda u,v:coat(side,pi*u,573+61*v,-4.5),binding,reverse=not rev)
        piping(tag+' | collar roll',[coat(side,pi*i/92,635,-1.8) for i in range(93)],2.35,knit_edge)
        piping(tag+' | collar seam',[coat(side,pi*i/86,577,.22) for i in range(87)],.88,stitch)
        surface(tag+' | tricot lower binding',110,5,
                lambda u,v:coat(side,pi*u,10.2*v,1.6+1.2*sin(pi*v)),binding,(1.,1.),rev)
        for h in (1.0,9.7):
            piping(tag+' | hem stitching',[coat(side,pi*i/118,h,1.9) for i in range(119)],.86,cord)
        for a in (1.23,1.99):
            piping(tag+' | side panel seam',[coat(side,a+.042*sin(i/19),10+5*i,.28) for i in range(76)],.89,stitch)
        for back in [False,True]:
            def raglan(t):
                a=.86+.49*ease(1-t)+.094*sin(t*pi)
                return coat(side,pi-a if back else a,340+t*237,.54)
            piping(tag+' | raglan flat seam',[raglan(i/62) for i in range(63)],1.03,stitch)
        arm_shell=surface(tag+' | shaped sleeve',61,117,
                lambda u,v:arm(side,tau*u,-16+577*v),knit,(1.04,1.67),rev)
        arm_shell.data.materials.append(lining)
        mod=arm_shell.modifiers.new('Turned sleeve edge','SOLIDIFY')
        mod.thickness=2.7*SCALE
        mod.material_offset=1
        mod.material_offset_rim=1
        surface(tag+' | soft cuff',64,6,lambda u,v:arm(side,tau*u,-16+11*v,1.2+1.3*sin(pi*v)),
                binding,(1.,1.),rev)
        for h in (-15.5,-5):
            piping(tag+' | cuff piping',[arm(side,tau*i/76,h,1.15) for i in range(77)],1.1,cord)
        piping(tag+' | elbow seam',[arm(side,-.48+.58*i/105,-5+i*4.65,.52) for i in range(106)],.88,stitch)
        # Zip facings are continuous around the split at the neckline.
        def edge(h, dx=0, lift=0):
            return coat(side,0,h) + Vector((dx*side,-lift,0))*SCALE
        piping(tag+' | tape',[edge(i*635/144,1.8,1.25) for i in range(145)],3.08,zipper,.64,10)
        piping(tag+' | zipper welt',[edge(i*635/144,5,1.52) for i in range(145)],1.62,knit_edge,.79)
        piping(tag+' | fine overlock',[edge(i*635/144,7.7,1.02) for i in range(145)],.75,stitch)
        hand(side,tag)
    piping('Main coil',[coat(1,0,h)+Vector((-1.8,-2.7,0))*SCALE for h in range(3,450,3)],2.4,coil,.6)
    stop=coat(1,0,450)+Vector((-1.7,-4,0))*SCALE
    buckle('Front',stop,1.08,-.13)
    sliders('Lower stop',[(coat(1,0,7)+Vector((-1.8,-3.,0))*SCALE,9,5,12,0)],coil,1.1)
    teeth=[]
    for n in range(146):
        h=10+2.92*n
        teeth.append((coat(1,0,h)+Vector((-1.8+.5*(-1)**n,-4.25,0))*SCALE,3.9,1.7,1.66,0))
    sliders('Main zip | interlocking teeth',teeth,hardware)
    chest()


def buckle(name,p,k,lean):
    def at(x,y,z):
        return p+Vector((x+lean*z,y,z))*(k*SCALE)
    sliders(name+' | zip slider',[(at(0,0,0),10*k,6*k,14*k,0)],hardware,1.68*k)
    sliders(name+' | slider recess',[(at(0,-3.1,0),5*k,1*k,9*k,0)],zipper,.5*k)
    piping(name+' | pull loop',[at(3*cos(tau*i/24),-5,-6+7*sin(tau*i/24)) for i in range(25)],1.35*k,hardware)
    sliders(name+' | pull tab',[(at(0,-5,-18),6*k,3.5*k,16*k,lean)],coil,1.15*k)
    sliders(name+' | tab trim',[(at(0,-7,-20),4.6*k,.9*k,1.5*k,lean)],stitch,.25*k)


def hand(side,tag):
    def welt(t,dx=0,offset=1.5):
        return coat(side,.694+.155*t+.003*sin(t*pi)+dx,60+145*t,offset)
    piping(tag+' | pocket shadow',[welt(i/50,0,1.4) for i in range(51)],7.2,zipper,.37,12)
    piping(tag+' | welt binding',[welt(i/50,.008,2.25) for i in range(51)],5.7,binding,.47,12)
    for dx in (-.059,.059):
        piping(tag+' | welt stitch',[welt(i/50,dx,.96) for i in range(51)],.91,stitch)
    buckle(tag+' pocket',welt(.984,-.028,4.1),.52,.21*side)


def chest():
    def line(t,dx=0,lift=2):
        return coat(1,.172+.01*t+dx,324+124*t,lift)
    piping('Chest | zipped pocket',[line(i/44,0,1.7) for i in range(45)],6.1,zipper,.45,12)
    for dx in (-.028,.028):
        piping('Chest | pocket facing',[line(i/44,dx,2.1) for i in range(45)],1.66,binding)
    sliders('Chest | zip teeth',[(line(i/44,0,4.2),3.8,1.7,1.8,0) for i in range(44)],hardware)
    buckle('Chest',line(.966,0,5.0),.8,.1)


def studio(a):
    global knit,lining,binding,cord,stitch,knit_edge,zipper,coil,hardware,stand
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system='NONE'
    scene.render.engine='CYCLES'
    scene.render.threads_mode='FIXED'
    scene.render.threads=3
    scene.cycles.device='CPU'
    scene.cycles.samples=a.samples
    scene.cycles.max_bounces=3
    scene.cycles.diffuse_bounces=1
    scene.cycles.glossy_bounces=1
    scene.cycles.use_denoising=True
    scene.cycles.denoiser='OPENIMAGEDENOISE'
    scene.cycles.denoising_use_gpu=False
    scene.cycles.denoising_input_passes='RGB_ALBEDO_NORMAL'
    scene.cycles.seed=215
    scene.render.use_persistent_data=True
    scene.render.film_transparent=True
    scene.render.resolution_x=scene.render.resolution_y=a.size
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGBA'
    scene.render.image_settings.color_depth='8'
    scene.render.filepath='//renders/'
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=-.98
    scene.world=bpy.data.worlds.new('Neutral ambient')
    scene.world.use_nodes=True
    env=scene.world.node_tree.nodes['Background']
    env.inputs[0].default_value=(.86,.83,.78,1)
    env.inputs[1].default_value=.39
    stand=bpy.data.objects.new('Illustrative knit jacket | unscaled',None)
    stand['note']='Unbranded 3D concept. Proportions only. Not a manufacturer model.'
    bpy.context.collection.objects.link(stand)
    knit=material('Heather knit | loop grain',a.color,.81,nap=.24,cloth=yarn(a.color))
    knit_edge=material('Turned knit edge',a.color,.78,nap=.17)
    lining=material('Brushed inside','#696864',.91,nap=.12)
    inside=lining.node_tree.nodes.get('Principled BSDF')
    inside.inputs['Emission Color'].default_value=lining.diffuse_color
    inside.inputs['Emission Strength'].default_value=.52
    binding=material('Graphite tricot','#575755',.77,nap=.14)
    cord=material('Elastic trim','#353637')
    stitch=material('Flatlock seam','#626361')
    zipper=material('Zip tape','#1f2020')
    coil=material('Coil graphite','#282728',.56,.16)
    hardware=material('Satin metal','#98938A',.35,.71)
    build_jacket()
    def aim(obj):
        obj.rotation_euler=(-obj.location).to_track_quat('-Z','Y').to_euler()
    def lamp(name,xyz,energy,size,tint):
        data=bpy.data.lights.new(name,'AREA')
        data.energy=energy
        data.shape='DISK'
        data.size=size
        data.color=tint
        obj=bpy.data.objects.new(name,data)
        bpy.context.collection.objects.link(obj)
        obj.location=xyz
        aim(obj)
    lamp('Large softbox',(-3.5,-3.2,4.1),435,4.,(1.,.93,.82))
    lamp('Bounce',(3.1,-3.7,1.3),179,3.2,(1.,.99,1.))
    lamp('Back edge',(1.5,2.5,3.6),465,2.8,(.99,.99,1.))
    cam=bpy.data.cameras.new('Apparel portrait')
    cam.type='ORTHO'
    cam.ortho_scale=2.30
    camera=bpy.data.objects.new('Product camera',cam)
    bpy.context.collection.objects.link(camera)
    camera.location=(0,-8,1.06)
    aim(camera)
    scene.camera=camera
    return scene


def main(a):
    out=a.out
    out.mkdir(exist_ok=True,parents=True)
    scene=studio(a)
    for o in [stand,*stand.children_recursive]:
        o.select_set(True)
    bpy.context.view_layer.objects.active=stand
    bpy.context.view_layer.update()
    bpy.ops.export_scene.gltf(filepath=str(out/'product.glb'),export_format='GLB',use_selection=True,
        export_animations=False,export_cameras=False,export_lights=False,export_apply=True,export_extras=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'product.blend'),compress=True,check_existing=False,relative_remap=False)
    if a.frames:
        (out/'frames').mkdir()
    for i in range(max(1,a.frames)):
        stand.rotation_euler.z=tau*i/max(1,a.frames)
        scene.render.filepath=str(out/'frames'/f'{i+1:04d}.png' if a.frames else out/'front.png')
        bpy.ops.render.render(write_still=True)
        if i==0 and a.frames:
            shutil.copyfile(scene.render.filepath,out/'front.png')
    desc=dict(template='garment',kind='stand-collar raglan zip fleece',color=a.color.upper(),
              frames=a.frames,size=a.size,samples=a.samples,unit='relative',illustration=True,
              note='独立三维示意。造型按参考图估计，无实物尺寸、商标或原厂授权声明。',
              frame_pattern='frames/%04d.png',first_frame=1,blender=bpy.app.version_string)
    (out/'recipe.json').write_text(json.dumps(desc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(desc,ensure_ascii=False),flush=True)


if __name__=='__main__':
    a=options()
    try:
        import bpy
        from mathutils import Vector
    except ImportError:
        sys.exit('Use a Python environment with bpy 4.5 or Blender in background mode.')
    main(a)
