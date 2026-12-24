"""Render a CGI landing and product reveal using merchant.py's product.glb.

python3 blender/landing.py --product ./output/nova --out ./output/landing --plates
For an offline draft add --width 360 --height 640 --fps 16 --samples 2.
The GLB is packed into the animated .blend. The MP4 optionally uses a local music file.
"""
import argparse
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
from math import sin, cos, pi, tau

def run_blender(argv):
    script = str(Path(__file__).resolve())
    py = os.getenv('VELA_PYTHON')
    blender = os.getenv('BLENDER') or shutil.which('blender')
    app = Path('/Applications/Blender.app/Contents/MacOS/Blender')
    cache = Path.home()/'.cache'/'vela-blender'/'env'/'bin'/'python'
    if py:
        launch = [py,script]
    elif blender or app.is_file():
        launch = [blender or str(app),'--background','--factory-startup','--python-exit-code','1',
                  '--python',script,'--']
    elif cache.is_file():
        launch = [str(cache),script]
    else:
        sys.exit('请先安装 Blender 或 bpy 4.5。')
    if os.getenv('_LANDING_STARTED'):
        sys.exit('所指定 Python 环境缺少 bpy 4.5。')
    os.execvpe(launch[0],launch+argv,dict(os.environ,_LANDING_STARTED='1'))

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--product',type=Path,required=True,help='merchant.py output folder')
parser.add_argument('--out',type=Path,required=True,help='Empty destination')
parser.add_argument('--width',type=int,default=540)
parser.add_argument('--height',type=int,default=960)
parser.add_argument('--fps',type=int,default=24)
parser.add_argument('--seconds',type=int,choices=(5,6),default=6,help='Duration, including product reveal')
audio=parser.add_mutually_exclusive_group()
audio.add_argument('--music',type=Path,help='Local MP3, M4A, AAC, OGG, WAV or FLAC track')
audio.add_argument('--no-music',action='store_true',help='Keep the video silent')
parser.add_argument('--samples',type=int,default=3)
parser.add_argument('--proof',action='store_true',help='Render only key stills for visual review')
parser.add_argument('--plates',action='store_true',help='Also render empty.jpg and smoke.jpg for overlay previews')
argv = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
p = parser.parse_args(argv)
out = p.out.expanduser().resolve()
asset = p.product.expanduser().resolve()/'product.glb'
audio_formats={'.mp3':'mp3','.m4a':'mov','.aac':'aac','.wav':'wav','.ogg':'ogg','.flac':'flac'}
music=None
if p.music:
    music=p.music.expanduser().resolve()
    if not music.is_file() or music.suffix.lower() not in audio_formats:
        parser.error('请选择已有的本地 MP3、M4A、AAC、WAV、OGG 或 FLAC 音频文件。')
elif not p.no_music:
    folder=Path(__file__).resolve().parent
    candidates=[folder/'burst.mp3']
    if folder.name=='blender':
        candidates.append(folder.parent/'public'/'burst.mp3')
    music=next((path for path in candidates if not path.is_symlink() and path.is_file()
                and path.stat().st_size),None)
if not asset.is_file():
    parser.error('先用 merchant.py 创建商品模型，再指定其输出目录。')
if out.exists() and (not out.is_dir() or any(out.iterdir())):
    parser.error('请指定一个空白输出目录。')
if not (120 <= p.width <= 2160 and p.width <= p.height <= 3840 and
        p.width%2==p.height%2==0 and 8<=p.fps<=60 and 1<=p.samples<=128):
    parser.error('请用偶数宽高的竖屏画幅、8–60 fps 和 1–128 次采样。')
try:
    import bpy
except ImportError:
    run_blender(argv)
from mathutils import Vector
import bmesh

ffmpeg = os.environ.get('FFMPEG') or os.environ.get('IMAGEIO_FFMPEG_EXE') or shutil.which('ffmpeg')
if not ffmpeg:
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit('请安装 FFmpeg 并指定 FFMPEG 路径。')

def ff(*arguments):
    return subprocess.run([ffmpeg,'-hide_banner','-v','error','-nostdin','-y',*map(str,arguments)],
                          stdout=subprocess.PIPE,check=True).stdout

def soundtrack(path,seconds):
    if not path:
        return ['-map','0:v:0','-an']
    source=['-protocol_whitelist','file','-f',audio_formats[path.suffix.lower()]]
    # Check the actual local stream before starting the long render.
    try:
        ff(*source,'-i',path,'-map','0:a:0','-t','0.3','-f','null','-')
    except subprocess.CalledProcessError:
        sys.exit('无法读取配乐文件，请检查音频或用 --no-music 输出静音片。')
    return [*source,'-stream_loop','-1','-i',path,'-map','0:v:0','-map','1:a:0',
            '-af',f'aresample=48000,atrim=duration={seconds},asetpts=PTS-STARTPTS,'
                  f'afade=t=in:d=0.04,afade=t=out:st={seconds-.35}:d=0.35,'
                  'alimiter=limit=0.93:level=false:latency=true',
            '-c:a','aac','-b:a','160k','-ar','48000','-ac','2']

tracks=soundtrack(music,p.seconds) if not p.proof else []
random.seed(421)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.render.use_persistent_data = True
sc.cycles.samples = p.samples
sc.cycles.max_bounces = 2
sc.cycles.use_denoising = True
if hasattr(sc.cycles,'denoising_quality') and p.samples<=3:
    sc.cycles.denoising_quality = 'FAST'
sc.render.resolution_x = p.width
sc.render.resolution_y = p.height
sc.render.resolution_percentage = 100
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_mode = 'RGB'
sc.render.image_settings.compression = 10
sc.render.fps = p.fps
sc.frame_start, sc.frame_end = 1, p.fps*p.seconds
sc.view_settings.view_transform = 'AgX'
sc.view_settings.look = 'AgX - Medium High Contrast'
sc.world = bpy.data.worlds.new('Atmosphere')
sc.world.use_nodes = True
nodes = sc.world.node_tree.nodes
nodes['Background'].inputs[0].default_value = (.43,.65,.95,1)
nodes['Background'].inputs[1].default_value = .68

def link(name, data, xyz, parent=None):
    o = bpy.data.objects.new(name,data)
    sc.collection.objects.link(o)
    o.parent = parent
    o.location = xyz
    return o

def mat(name,color,metal=0,rough=.4,bright=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes.get('Principled BSDF')
    m.diffuse_color = (*color,1)
    bs.inputs['Base Color'].default_value = (*color,1)
    bs.inputs['Metallic'].default_value = metal
    bs.inputs['Roughness'].default_value = rough
    if bright:
        bs.inputs['Emission Color'].default_value = (*color,1)
        bs.inputs['Emission Strength'].default_value = bright
        m.cycles.emission_sampling = 'NONE'
    return m

white = mat('Frost white',(.88,.88,.81),.21,.31)
orange = mat('Burnt orange',(.99,.125,.019),.22,.31)
ink = mat('Graphite',(.027,.041,.07),.45,.3)
steel = mat('Steel',(.31,.37,.43),.75,.24)
deck = mat('Pad',(.085,.13,.17),.22,.46)
blue = mat('Haze',(.21,.31,.43),0,.9)
flame = mat('Exhaust', (1,.16,.018),bright=7)
spark = mat('Incandescent core',(1,.63,.21),bright=22)
smoke = mat('Rolling vapour',(.79,.78,.75),0,.95)
amber = mat('Beacon',(1,.19,.025),bright=3.2)
sun = mat('Sun',(1,.55,.21),bright=7)

def shape(name, kind, xyz, dims, m, parent=None, bevel=0):
    data = bpy.data.meshes.new(name)
    bm = bmesh.new()
    if kind=='box':
        bmesh.ops.create_cube(bm,size=1)
        for v in bm.verts:
            v.co.x*=dims[0]
            v.co.y*=dims[1]
            v.co.z*=dims[2]
    elif kind=='cloud':
        bmesh.ops.create_icosphere(bm,subdivisions=2,radius=1)
        for v in bm.verts:
            v.co *= random.uniform(.84,1.14)
        for f in bm.faces:
            f.smooth=True
    else:
        r1,r2,h=dims
        bmesh.ops.create_cone(bm,cap_ends=True,segments=64 if max(r1,r2)>.35 else 16,
                              radius1=r1,radius2=r2,depth=h)
        for f in bm.faces:
            f.smooth = len(f.verts)<=4
    bm.to_mesh(data)
    bm.free()
    obj = link(name,data,xyz,parent)
    data.materials.append(m)
    if bevel:
        edge = obj.modifiers.new('Rolled edge','BEVEL')
        edge.width = bevel
        edge.segments = 3
        edge.harden_normals = True
    return obj

def cyl(name,z,r,h,m,parent=None,top=None,bevel=0):
    return shape(name,'cyl',(0,0,z),(r,top if top is not None else r,h),m,parent,bevel)

def box(name,at,dims,m,parent=None,bevel=0):
    return shape(name,'box',at,dims,m,parent,bevel)

def rod(name,start,end,r,m,parent=None):
    a,b=Vector(start),Vector(end)
    o=shape(name,'rod',(a+b)*.5,(r,r,(b-a).length),m,parent)
    o.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler()
    return o

def light(name,at,target,w,energy,color,parent=None):
    lamp=bpy.data.lights.new(name,'AREA' if w else 'POINT')
    lamp.energy=energy
    lamp.color=color
    if w:
        lamp.shape='RECTANGLE'
        lamp.size=w
        lamp.size_y=w*1.55
    else:
        lamp.shadow_soft_size=.75
    o=link(name,lamp,at,parent)
    o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
    return o

# Sky gradient and low sun, separated from the physical lighting.
sky=mat('Twilight',(.2,.4,.8))
tree=sky.node_tree
separate=tree.nodes.new('ShaderNodeSeparateXYZ')
coord=tree.nodes.new('ShaderNodeTexCoord')
ramp=tree.nodes.new('ShaderNodeValToRGB')
emission=tree.nodes.new('ShaderNodeEmission')
tree.links.new(coord.outputs['Generated'],separate.inputs[0])
tree.links.new(separate.outputs['Z'],ramp.inputs[0])
tree.links.new(ramp.outputs[0],emission.inputs[0])
tree.links.new(emission.outputs[0],tree.nodes['Material Output'].inputs['Surface'])
for pos,col in [(0,(1,.27,.08)),(.16,(1,.50,.22)),(.25,(.49,.55,.73)),(.47,(.075,.24,.58)),(.82,(.018,.054,.19))]:
    x=ramp.color_ramp.elements.new(pos) if pos else ramp.color_ramp.elements[0]
    x.color=(*col,1)
ramp.color_ramp.elements[-1].color=(.015,.04,.1,1)
wall=box('Horizon',(0,45,24),(200,.1,68),sky)
wall.visible_shadow=False
wall.visible_diffuse=False
disc=shape('Sun','disc',(-6.7,33,4.1),(1.73,1.73,.03),sun)
disc.rotation_euler.x=pi/2
disc.visible_shadow=False
for i in range(42):
    x=random.uniform(-30,30)
    c=shape('Coastal range','cloud',(x,random.uniform(21,29),-1),None,blue)
    c.scale=(random.uniform(2,7),2,random.uniform(.75,3.2))
box('Sea',(0,0,-.87),(90,82,.2),steel)
cyl('Landing pad',-.38,6.3,.74,deck,bevel=.08)
for radius,paint in [(5.79,amber),(5.74,ink),(5,steel),(4.96,deck),(3.75,white),(3.65,deck),
                     (3.02,orange),(2.86,ink),(2.78,deck),(2.15,steel),(2.12,deck)]:
    cyl('Pad | inlay',.006-.002*radius,radius,.012,paint)
for i in range(32):
    pivot=link('Pad | angle',None,(0,0,0))
    pivot.rotation_euler.z=tau*i/32
    box('Mark',(0,4.4,.012),(.18,.57,.015),orange if i%4 else white,pivot)
    box('Lamp',(0,5.9,.05),(.46,.11,.11),amber,pivot)
for sign in (-1,1):
    tower=link('Service mast',None,(sign*5.1,6.8,-.8))
    for x in (-.33,.33):
        rod('Truss',(x,0,0),(x,0,8),.073,steel,tower)
    for i in range(9):
        a=.33*(-1)**i
        rod('Diagonal',(a,0,i*.85),(-a,0,(i+1)*.85),.044,steel,tower)
    for i in range(3):
        box('Platform',(0,0,3.8+i*1.86),(1.1,1,.16),ink,tower)
    box('Beacon',(0,0,7.85),(.88,.55,.15),amber,tower)
    rod('Antenna',(0,0,8),(0,0,9.2),.025,steel,tower)
    box('Signal',(0,0,9.25),(.11,.11,.19),flame,tower)

rocket=link('Booster',None,(0,0,0))
for z,r,h,m,t in [(.86,.47,.52,steel,.31),(1.23,.83,.31,ink,.86),(1.76,.86,.76,ink,.81),
                  (5.74,.8,7.35,white,.8),(9.64,.81,.5,ink,.81),(9.92,.81,.13,steel,.78),
                  (2.45,.808,.23,orange,.808),(8.81,.808,.31,orange,.808),(9.18,.81,.05,ink,.81)]:
    cyl('Booster | shell',z,r,h,m,rocket,t,.014)
for i in range(7):
    cyl('Bell | cooling fins',.66+i*.061,.462-i*.018,.02,ink,rocket)
for z in (2.12,2.7,4,6.2,8.14,8.6,9.39,9.58,9.76):
    cyl('Coupling',z,.814,.029,steel,rocket)
for sign in (-1,1):
    rod('Transfer line',(.6*sign,-.58,2.03),(.6*sign,-.58,9.42),.046,steel,rocket)
    for k in range(7):
        box('Clamp',(.6*sign,-.58,2.44+k*1.09),(.118,.118,.08),ink,rocket)
legs=[]
for i in range(4):
    pivot=link('Mount',None,(0,0,0),rocket)
    pivot.rotation_euler.z=tau*i/4+.49
    box('Grid fin',(1.14,0,9.47),(.99,.57,.08),steel,pivot)
    for j in range(8):
        box('Grid fin | rib',(.82+j*.108,0,9.57),(.033,.57,.18),ink,pivot)
    for side in (-.26,0,.26):
        box('Grid fin | brace',(1.17,side,9.57),(.84,.038,.18),ink,pivot)
    leg=link('Deployable landing strut',None,(.77,0,2.53),pivot)
    legs.append(leg)
    for side in (-1,1):
        rod('Leg',(.04,side*.205,0),(1.6,side*.044,-2.46),.076,ink,leg)
        rod('Fork',(.1,side*.136,-.36),(1.22,side*.03,-2.03),.047,steel,leg)
    rod('Damper',(.55,0,-.93),(1.54,0,-2.33),.13,steel,leg)
    rod('Damper sleeve',(.49,0,-.81),(1.02,0,-1.65),.145,ink,leg)
    box('Foot',(1.6,0,-2.43),(.53,.37,.156),ink,leg,.04)
    box('Reflector',(1.61,0,-2.36),(.38,.38,.043),orange,leg)
jet=link('Exhaust',None,(0,0,.68),rocket)
cyl('Plume',-1.65,.01,3.3,flame,jet,.44)
cyl('Core',-.9,.15,1.8,spark,jet,.404)
for i in range(14):
    a=tau*i/14
    h=random.uniform(1,3.14)
    shape('Jet','cone',(.252*cos(a),.252*sin(a),-h/2),(.002,.12,h),spark if i%3 else flame,jet)
glow=light('Jet light',(0,-.48,.52),(0,0,0),0,2000,(1,.21,.036),rocket)
light('Key',(-6.3,-9,14),(0,0,5),6,2320,(1,.91,.8))
light('Edge',(4,4,8),(0,0,5),3,1550,(.46,.75,1))
light('Solar flare',(-6,6,6),(0,0,4),4,3800,(1,.48,.2))
light('Fill',(6,-7,5),(0,0,4),5,770,(.9,.93,1))
clouds=[]
for i in range(76):
    a=tau*(i+.38)/76
    distance=random.uniform(3.6,8.7)
    s=random.uniform(.36,.91)
    c=shape('Vapour','cloud',(0,0,0),None,smoke)
    for k in range(2):
        puff=link('Spray',c.data,(.55*cos(a+k*pi),.55*sin(a+k*pi),.25+.34*k),c)
        puff.rotation_euler=(k,a,1)
        puff.scale=(.71,.69,.68) if k==0 else (.57,.57,.59)
    clouds.append((c,a,distance,s,random.uniform(1.03,1.8)))
# Import the real merchant meshes and embedded print. Preserve their aspect ratio.
previous=set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=str(asset))
added=set(bpy.data.objects)-previous
product=link('Product | matched reveal',None,(0,0,0))
for o in added:
    if not o.parent:
        o.parent=product
bpy.context.view_layer.update()
bounds=[o.matrix_world @ Vector(v) for o in added if o.type=='MESH' for v in o.bound_box]
if not bounds:
    sys.exit('模型没有可渲染的几何体。')
sx,sy,sz=[max(v[k] for v in bounds)-min(v[k] for v in bounds) for k in range(3)]
hero_scale=min(9.0/sz,5.8/math.hypot(sx,sy))
flash=light('Match flash',(0,-4.5,5),(0,0,4),6,0,(1,.81,.58))
camera=link('Portrait camera',bpy.data.cameras.new('Portrait'),(0,-18,5))
camera.data.lens=48
sc.camera=camera
def clip(n):
    return max(0,min(n,1))
def ease(n):
    u=clip(n)
    return u*u*(3-2*u)
def animate(obj,**kwargs):
    for k,value in kwargs.items():
        setattr(obj,k,value)
        obj.keyframe_insert(data_path=k,frame=f)
for f in range(sc.frame_start,sc.frame_end+1):
    t=(f-1)/p.fps
    altitude=9*(1-clip(t/1.92))**1.39
    flight=t<2.32
    animate(rocket,location=(0,0,altitude if flight else -80))
    for leg in legs:
        animate(leg,rotation_euler=(0,.55*(1-ease((t-.32)/1.28)),0))
    throttle=(1-ease((t-1.78)/.22))
    animate(jet,scale=(.91,.91,max(.001,(1+sin(f*6.24)*.08+random.uniform(-.14,.19))*throttle)))
    animate(glow.data,energy=2350*throttle)
    for c,a,d,size,birth in clouds:
        u=ease((t-birth)/1.24)
        distance=d*u
        radius=.0001+size*(u**.42)*(1-ease((t-2.35)/1.82))
        animate(c,location=(distance*cos(a),distance*sin(a),radius*(.53+u*.67)),
                scale=(radius*1.46,radius,radius*.86),rotation_euler=(a+u,a-u,0))
    spin=ease((t-2.35)/(p.seconds-2.73))
    settle=ease((t-2.43)/.72)
    z=sz*hero_scale*.5+.12+.41*(1-settle)+.055*sin(t*4) if not flight else -80
    animate(product,location=(0,0,z),scale=(hero_scale,)*3,
            rotation_euler=(.035,.15*sin(spin*pi),-tau*(1-spin)))
    animate(flash.data,energy=98000*math.exp(-((t-2.32)/.071)**2))
    angle=.26*(1-ease(t/2.2))
    distance=(18.9+2*(1-ease(t/2.2))-2.55*ease((t-2.4)/(p.seconds-2.58)))*max(1,.5625*p.height/p.width)
    pos=Vector((distance*sin(angle),-distance*cos(angle),4.27+altitude*.84+1.85*ease(t/2.1)))
    aim=Vector((0,0,5.04+altitude*.885+(sz*hero_scale*.5-4.89)*settle))
    animate(camera,location=pos,rotation_euler=(aim-pos).to_track_quat('-Z','Y').to_euler())

frames=out/'frames'
frames.mkdir(parents=True)
sc.frame_set(1)
sc.render.filepath='//frames/'
if bpy.context.screen:
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_perspective='CAMERA'
            area.spaces.active.overlay.show_overlays=False
            area.spaces.active.shading.color_type='TEXTURE'
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(out/'landing.blend'),compress=True)
keyframes=[1,round(p.fps*.9),round(p.fps*1.61),round(p.fps*2.08),
           round(p.fps*2.62),round(p.fps*(p.seconds-.1))]
def still(k):
    return frames/f'{k:04d}.png'
for k in keyframes if p.proof else range(1,sc.frame_end+1):
    sc.frame_set(k)
    sc.render.filepath=str(still(k))
    bpy.ops.render.render(write_still=True)
ff('-i',still(keyframes[2]),'-frames:v','1','-q:v','2',out/'poster.jpg')
ff('-i',still(keyframes[2]),'-i',still(keyframes[-1]),'-filter_complex','hstack=inputs=2',
   '-frames:v','1','-q:v','2',out/'preview.jpg')
if not p.proof:
    movie=out/'landing.mp4'
    ff('-framerate',p.fps,'-start_number','1','-i',frames/'%04d.png',*tracks,'-map_metadata','-1',
       '-c:v','libx264','-pix_fmt','yuv420p','-crf','16','-t',p.seconds,'-movflags','+faststart',movie)
    check=ff('-xerror','-nostats','-progress','pipe:1','-i',movie,'-map','0:v:0',
             *(['-map','0:a:0'] if music else []),'-f','null','-')
    counts=[int(line.split(b'=')[1]) for line in check.splitlines() if line.startswith(b'frame=')]
    if not counts or counts[-1]!=sc.frame_end:
        sys.exit('成片未完整解码，请检查原始帧。')
    ff('-i',movie,'-vf',f'fps=6/{p.seconds},scale=288:-2,tile=3x2','-frames:v','1','-q:v','2',
       out/'landing.jpg')
    manifest={'video':movie.name,'source':asset.name,'frames':counts[-1],'duration':p.seconds,
              'width':p.width,'height':p.height,'fps':p.fps,'blender':bpy.app.version_string,
              'music':music.name if music else None}
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if p.plates:
    # The animated project was saved before changing visibility for the two clean plates.
    for root in (rocket,product):
        for item in [root]+list(root.children_recursive):
            item.hide_render=True
    sc.render.image_settings.file_format='JPEG'
    sc.render.image_settings.quality=95
    for t,name in ((p.seconds-.1875,'empty'),(2.5,'smoke')):
        sc.frame_set(1+round(p.fps*t))
        sc.render.filepath=str(out/(name+'.jpg'))
        bpy.ops.render.render(write_still=True)
print('Saved',out,flush=True)

