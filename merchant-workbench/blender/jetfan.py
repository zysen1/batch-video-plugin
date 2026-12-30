"""Original unbranded cordless turbo fan study. Blender 4.5 Python, no external assets."""
import argparse
import json
import os
from math import pi, sin, cos, radians, copysign
from pathlib import Path
import shutil
import sys
import tempfile

for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','TBB_NUM_THREADS'):
    os.environ[key]='4'

import bpy

NOTE = '原创无品牌涡轮风扇外观示意。非商品实拍，不对应具体型号，不代表性能、工艺或实测尺寸。'
TAU = 2*pi
Z = .93
parts = []


def material(name, color, metal, rough, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes['Principled BSDF']
    m.diffuse_color = (*color,1)
    shader.inputs['Base Color'].default_value = (*color,1)
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = rough
    if glow:
        shader.inputs['Emission Color'].default_value = (*color,1)
        shader.inputs['Emission Strength'].default_value = glow
    return m


def mesh(name, verts, faces, mat, edge=0, smooth=True):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    data.materials.append(mat)
    obj = bpy.data.objects.new(name,data)
    bpy.context.collection.objects.link(obj)
    parts.append(obj)
    if smooth:
        for poly in data.polygons:
            poly.use_smooth = len(poly.vertices)==4
    if edge:
        mod = obj.modifiers.new('Edge radius','BEVEL')
        mod.width, mod.segments, mod.harden_normals = edge, 3, True
        obj.modifiers.new('Panel normals','WEIGHTED_NORMAL')
    return obj


def shell(name,rings,mat,closed=False):
    n = len(rings[0])
    faces = []
    for i in range(len(rings) if closed else len(rings)-1):
        a,b = i*n, (i+1)%len(rings)*n
        for j in range(n):
            k = (j+1)%n
            faces.append((a+j,a+k,b+k,b+j))
    if not closed:
        faces.extend([tuple(reversed(range(n))),tuple(range(b,b+n))])
    return mesh(name,[v for ring in rings for v in ring],faces,mat)


def turned(name,profile,mat,closed=False,n=96):
    rings = [[(x,r*cos(TAU*i/n),Z+r*sin(TAU*i/n)) for i in range(n)] for x,r in profile]
    return shell(name,rings,mat,closed)


def band(name,x,w,r,mat,b=.008,inside=None):
    p=[(x,r-b),(x+b*.3,r-b*.3),(x+b,r),(x+w-b,r),(x+w-b*.3,r-b*.3),(x+w,r-b)]
    if inside is not None:
        p.extend([(x+w,inside+b),(x+w-b,inside),(x+b,inside),(x,inside+b)])
    return turned(name,p,mat,inside is not None)


def box(name,xyz,dimensions,mat,edge=.008,rot=(0,0,0)):
    x,y,z=[s/2 for s in dimensions]
    verts=[(a*x,b*y,c*z) for c in (-1,1) for a,b in [(-1,-1),(1,-1),(1,1),(-1,1)]]
    obj=mesh(name,verts,[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],mat,edge,False)
    obj.location=xyz
    obj.rotation_euler=rot
    return obj


def disc(name,x,y,z,r,d,mat,edge=.004,axis='Y'):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=r,depth=d,location=(x,y,z),
                                       rotation=(pi/2,0,0) if axis=='Y' else (0,pi/2,0))
    obj=bpy.context.object
    parts.append(obj)
    obj.name=name
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth=len(p.vertices)==4
    bevel=obj.modifiers.new('Edge radius','BEVEL')
    bevel.width,bevel.segments,bevel.harden_normals=edge,3,True
    obj.modifiers.new('Machined normals','WEIGHTED_NORMAL')
    return obj


def vanes(name,x,ri,ro,count,sweep,width,depth,pitch,mat):
    verts,faces=[],[]
    for j in range(count):
        root=len(verts)
        for i in range(17):
            t=i/16
            r=ri+(ro-ri)*t
            angle=j*TAU/count+sweep*t*t
            for a,b in [(-1,-1),(1,-1),(1,1),(-1,1)]:
                theta=angle+a*width/(2*r)
                verts.append((x+b*depth/2+a*pitch*(1-.5*t),r*cos(theta),Z+r*sin(theta)))
            if i:
                for k in range(4):
                    a,b=root+4*i+k,root+4*i+(k+1)%4
                    faces.append((a-4,b-4,b,a))
        faces.extend([tuple(root+i for i in (3,2,1,0)),tuple(root+64+i for i in range(4))])
    return mesh(name,verts,faces,mat,.004)


def handle(name,profile,mat):
    def rounded(s): return copysign(abs(s)**.68,s)
    rings=[]
    for z,dx,rx,ry in profile:
        cx=.15-.255*z+dx
        rings.append([(cx+rx*rounded(cos(TAU*i/64)),ry*rounded(sin(TAU*i/64)),z) for i in range(64)])
    shell(name,rings,mat)


def model():
    body=material('Satin graphite',(.039,.047,.057),.69,.32)
    alloy=material('Machined gunmetal',(.098,.12,.15),.82,.24)
    trim=material('Orange enamel',(.96,.133,.009),.27,.27)
    dark=material('Jet black anodised',(.013,.016,.021),.61,.30)
    gap=material('Inset',(.003,.004,.006),0,.66)
    grip=material('Soft rubber',(.015,.018,.023),0,.59)
    steel=material('Steel',(.31,.354,.42),.86,.25)
    white=material('Status lights',(.60,.86,1.),.15,.23,1.3)
    # Air path runs along X. Both the nozzle bore and the rear intake are open.
    turned('Main barrel',[(-.93,.58),(-.921,.601),(-.898,.619),(-.86,.631),(-.74,.638),
           (-.09,.66),(.38,.675),(.52,.673),(.56,.663),(.58,.63)],body)
    band('Shoulder seam',-.979,.073,.598,gap)
    band('Front anodised ring',-1.085,.119,.611,trim,.016,.493)
    band('Collar lip',-1.142,.064,.58,alloy,.01,.49)
    turned('Nozzle',[(-1.976,.328),(-1.968,.344),(-1.948,.353),(-1.881,.355),
           (-1.81,.358),(-1.49,.416),(-1.36,.455),(-1.24,.52),(-1.17,.545),
           (-1.125,.551),(-1.062,.55),(-1.062,.472),(-1.55,.347),(-1.935,.283),
           (-1.966,.284),(-1.976,.297)],dark,True)
    band('Nozzle orange line',-1.87,.025,.362,trim,.004,.32)
    band('Precision edge',-1.985,.024,.334,alloy,.005,.286)
    band('Inner lining',-1.959,.78,.303,gap,.005,.282)
    band('Outlet shield',-1.59,.023,.28,alloy,.004,.257)
    vanes('Outlet fins',-1.58,.07,.29,10,.33,.017,.033,.006,alloy)
    band('Outlet center',-1.62,.06,.083,dark)
    for i in range(36):
        a=TAU*i/36
        box('Collar knurl',(-1.113,.58*cos(a),Z+.58*sin(a)),(.037,.008,.035),dark,.003,(a,0,0))
    band('Motor seam',.535,.085,.658,gap)
    band('Motor shell',.588,.324,.679,dark,.028,.552)
    for i in range(44):
        a=TAU*i/44
        box('Intake slot',(.746,.678*cos(a),Z+.678*sin(a)),(.204,.013,.041),gap,.006,(a,0,.0))
    band('Intake trim',.902,.071,.678,trim,.012,.585)
    band('Intake guard',.965,.148,.671,body,.033,.588)
    band('Inner rim',1.074,.037,.608,alloy,.008,.57)
    band('Inner air duct',.55,.497,.593,gap,.01,.565)
    band('Rotor cavity',.70,.03,.57,gap)
    vanes('Swept impeller',.881,.117,.56,11,-.55,.136,.015,.078,alloy)
    band('Rotor hub',.765,.246,.156,dark,.023)
    vanes('Swept safety grille',1.074,.127,.61,26,.39,.027,.054,0,body)
    band('Grille brace',1.077,.033,.392,dark,.005,.373)
    band('Intake badge',1.036,.097,.174,dark,.019)
    band('Orange hub',1.131,.015,.121,trim,.004,.103)
    band('Hub cap',1.127,.02,.094,body,.008)
    # Tapered, angled handle with a separate overmould and a standing foot.
    handle('Grip chassis',[(-2.025,0,.295,.257),(-1.99,0,.33,.28),(-1.91,0,.349,.294),
          (-1.6,0,.329,.28),(-.62,0,.303,.262),(-.23,0,.312,.273),(-.06,0,.329,.285),
          (.04,.005,.367,.308),(.155,.028,.465,.348),(.286,.032,.56,.393),(.557,.004,.675,.45)],body)
    handle('Overmould',[(-1.792,0,.343,.292),(-1.769,0,.347,.294),
          (-1.53,0,.335,.288),(-.694,0,.312,.272),(-.656,0,.311,.269)],grip)
    for i in range(13):
        z=-1.67+i*.072
        w=.344-i*.00265
        handle('Grip tread',[(z,0,w-.005,w*.845),(z+.006,0,w+.002,w*.86),
              (z+.017,0,w+.003,w*.86),(z+.024,0,w-.005,w*.845)],grip)
    handle('Base trim',[(-1.862,0,.35,.296),(-1.853,0,.355,.3),(-1.826,0,.354,.3),(-1.818,0,.35,.297)],trim)
    handle('Rubber heel',[(-2.082,0,.285,.236),(-2.076,0,.316,.265),(-2.048,0,.345,.293),
                          (-1.986,0,.357,.302),(-1.966,0,.354,.30)],grip)
    box('Trigger recess',(-.084,0,-.317),(.116,.334,.488),gap,.056,(0,-.25,0))
    box('Orange trigger',(-.139,0,-.34),(.113,.266,.37),trim,.055,(0,-.25,0))
    for i in range(4):
        z=-.425+i*.055
        box('Trigger texture',(-.197-.255*(z+.34),0,z),(.012,.184,.011),trim,.005,(0,-.25,0))
    for sign in (-1,1):
        for x,z in [(-.65,Z),(.395,Z+.193),(.395,Z-.193)]:
            y=(.635 if x<0 else .647)*sign
            disc('Countersink',x,y,z,.044,.021,gap)
            disc('Torx head',x,y+.009*sign,z,.029,.014,alloy)
            box('Slot',(x,y+.016*sign,z),(.038,.005,.009),gap,.002,(0,.54,0))
    for rad,y,depth,mat in [(.203,-.645,.066,dark),(.167,-.676,.023,alloy),(.148,-.693,.024,trim),
                            (.139,-.704,.024,dark),(.119,-.714,.019,body)]:
        disc('Power selector',-.129,y,Z,rad,depth,mat)
    for i in range(25):
        a=radians(37+286*i/24)
        box('Power symbol',(-.129+.064*sin(a),-.724,Z+.064*cos(a)),(.016,.004,.012),white,.001,(0,a,0))
    box('Power symbol',(-.129,-.724,Z+.049),(.012,.004,.066),white,.001)
    box('Charge indicator',(.25,-.278,-.375),(.102,.025,.365),gap,.012,(0,-.25,0))
    for i in range(4):
        z=-.26-i*.076
        box('Battery segment',(.155-.255*z,-.293,z),(.05,.009,.023),white if i<3 else alloy,.004,(0,-.25,0))
    root=bpy.data.objects.new('Turbo fan | original concept',None)
    bpy.context.collection.objects.link(root)
    root['note']=NOTE
    for part in parts:
        part.parent=root
        part.location.x+=.37
        part.location.z+=.25
    return root


def studio(a):
    scene=bpy.context.scene
    scene.render.engine='CYCLES'
    scene.render.threads_mode='FIXED'
    scene.render.threads=5
    scene.cycles.device='CPU'
    scene.cycles.max_bounces=3
    scene.cycles.diffuse_bounces=1
    scene.cycles.glossy_bounces=2
    scene.cycles.use_denoising=True
    scene.cycles.denoiser='OPENIMAGEDENOISE'
    scene.cycles.denoising_use_gpu=False
    scene.cycles.denoising_prefilter='NONE'
    scene.cycles.denoising_input_passes='RGB_ALBEDO_NORMAL'
    if hasattr(scene.cycles,'denoising_quality'):
        scene.cycles.denoising_quality='FAST'
    scene.render.use_persistent_data=True
    scene.render.film_transparent=True
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGBA'
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.world=bpy.data.worlds.new('Studio')
    scene.world.use_nodes=True
    scene.world.node_tree.nodes['Background'].inputs[1].default_value=.37
    def aim(o):
        o.rotation_euler=(-o.location).to_track_quat('-Z','Y').to_euler()
    for name,xyz,energy,w,h,tint in [
        ('Softbox',(-3,-4,6),690,4.3,3.5,(1,.96,.91)),
        ('Pale edge',(2,3,5),880,4,.84,(.8,.9,1)),
        ('Left strip',(-4,2,1),460,.75,4,(1,.91,.84)),
        ('Right strip',(4,-1,2),425,1.25,4,(.85,.92,1)),
        ('Front fill',(0,-4,-1),103,4,2,(.95,.98,1))]:
        light=bpy.data.lights.new(name,'AREA')
        light.shape='RECTANGLE'
        light.size,light.size_y,light.color,light.energy=w,h,tint,energy
        o=bpy.data.objects.new(name,light)
        bpy.context.collection.objects.link(o)
        o.location=xyz
        aim(o)
    cam=bpy.data.cameras.new('Product camera')
    cam.type='ORTHO'
    cam.ortho_scale=4.56
    camera=bpy.data.objects.new(cam.name,cam)
    bpy.context.collection.objects.link(camera)
    scene.camera=camera
    camera.location=(-4.8,-8.8,2.35)
    aim(camera)
    bpy.ops.mesh.primitive_plane_add(size=100,location=(0,0,-1.833))
    plane=bpy.context.object
    plane.name='Studio shadow catcher'
    plane.is_shadow_catcher=True
    scene.use_nodes=True
    tree=scene.node_tree
    tree.nodes.clear()
    source=tree.nodes.new('CompositorNodeRLayers')
    over=tree.nodes.new('CompositorNodeAlphaOver')
    over.inputs[1].default_value=(4.3,4.3,4.3,1)
    out=tree.nodes.new('CompositorNodeComposite')
    tree.links.new(source.outputs['Image'],over.inputs[2])
    tree.links.new(over.outputs[0],out.inputs['Image'])
    return scene,plane


def keyboard_stage(scene):
    """Compact 65% keyboard & neutral work surface, built in the model's relative units."""
    from mathutils import Vector
    for ob in list(scene.objects):
        if ob.type=='LIGHT':
            ob.hide_render=True
    scene.use_nodes=False
    scene.render.film_transparent=False
    scene.render.resolution_x,scene.render.resolution_y=960,540
    scene.render.image_settings.color_mode='RGB'
    scene.render.image_settings.compression=12
    scene.cycles.samples=3
    scene.cycles.max_bounces=2
    scene.cycles.sample_clamp_indirect=2
    scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.62,.75,.96,1)
    scene.world.node_tree.nodes['Background'].inputs[1].default_value=.29
    scene.camera.data.type='PERSP'
    scene.camera.data.lens=56
    scene.camera.data.dof.use_dof=True
    scene.camera.data.dof.aperture_fstop=.79
    scene.camera.data.clip_end=150
    def lamp(name,position,target,energy,width,height,color):
        data=bpy.data.lights.new(name,'AREA')
        data.shape='RECTANGLE'
        data.size,data.size_y,data.energy,data.color=width,height,energy,color
        o=bpy.data.objects.new(name,data)
        bpy.context.collection.objects.link(o)
        o.location=position
        o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
    lamp('Window',(-5,-5,8),(-1,0,1),970,4.7,4.7,(1,.93,.82))
    lamp('Rim',(0,4,7),(0,0,1.6),840,4.5,1,(.74,.9,1))
    lamp('Edge strip',(5,-2,4),(1.5,0,1.6),275,1,5,(.78,.85,1))
    chalk=material('PBT ivory',(.72,.715,.68),.015,.54)
    ink=material('Ink',(.021,.038,.065),.08,.53)
    slate=material('PBT blue',(.056,.098,.15),.22,.51)
    accent=material('Citrus',(.96,.178,.015),.15,.32)
    desk=material('Warm desk',(.32,.27,.21),0,.61)
    pad=material('Desk mat',(.13,.185,.219),0,.72)
    satin=material('Stone',(.52,.539,.553),.43,.31)
    box('Table',(0,0,-.21),(80,40,.4),desk,0)
    box('Mat edge',(0,-1.05,.013),(15,7.17,.05),ink,.024)
    box('Mousepad',(0,-1.05,.041),(14.94,7.11,.023),pad,.01)
    box('Monitor foot',(-1,5.6,.11),(5,2.3,.23),satin,.12)
    box('Stand',(-1,5.45,2),(1.44,.69,4),satin,.10)
    box('Display',(-1,4.62,5.66),(17,.37,9.5),ink,.15)
    box('Screen',(-1,4.413,5.66),(16.64,.06,9.15),ink,.03)
    box('Keyboard',(-.76,0,.2),(8.91,3.05,.29),ink,.12)
    box('Key bed',(-.76,0,.325),(8.74,2.93,.115),slate,.048)
    box('Underlay',(-.76,0,.384),(8.54,2.74,.039),ink,.017)
    layout=[
        ['esc','1','2','3','4','5','6','7','8','9','0','-','=',('back',2),'del'],
        [('tab',1.5),*'QWERTYUIOP','[',']',('|',1.5),'pg'],
        [('caps',1.75),*'ASDFGHJKL',';',("'",1),('enter',2.25),'end'],
        [('shift',2.25),*'ZXCVBNM',',','.','/',('shift',1.75),'^','fn'],
        [('ctrl',1.25),('alt',1.25),('cmd',1.25),('',6.25),'alt','fn','ctl','<','v','>']]
    for j,row in enumerate(layout):
        x=-.76-8*.53
        y=(2-j)*.53
        for val in row:
            text,w=val if isinstance(val,tuple) else (val,1)
            dx=.53*w
            base=x+dx/2
            if text in ('esc','enter'):
                key,paint=accent,chalk
            elif len(text)>1 or x>2.85 or text in ('<','v','>','^'):
                key,paint=slate,chalk
            else:
                key,paint=chalk,ink
            box('Keycap',(base,y,.517),(dx-.051,.476,.228),key,.05)
            if text:
                curve=bpy.data.curves.new('Legend','FONT')
                curve.body=text
                curve.size=.163 if len(text)>1 else .19
                curve.resolution_u=3
                curve.align_x,curve.align_y='CENTER','CENTER'
                obj=bpy.data.objects.new('Key legend',curve)
                bpy.context.collection.objects.link(obj)
                obj.location=(base,y,.632)
                obj.data.materials.append(paint)
            x+=dx
    # Low desk mouse and a control wheel.
    for xyz,scale,mt in [((5,0,.31),(.82,1.36,.57),chalk),((5,.68,.78),(.075,.253,.097),slate)]:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=20,location=xyz)
        ob=bpy.context.object
        ob.scale=scale
        ob.data.materials.append(mt)
        for face in ob.data.polygons:
            face.use_smooth=True


def usage_animation(scene,root,out):
    """An illustrative nozzle pass. Geometry is animated continuously at film rate."""
    import random
    from mathutils import Euler,Vector
    keyboard_stage(scene)
    rng=random.Random(1001)
    # Tapering streaks enter the key field and turn across the surface.
    mist=material('Airflow illustration',(.003,.338,1),.08,.24,.58)
    shader=mist.node_tree.nodes['Principled BSDF']
    shader.inputs['Alpha'].default_value=.82
    streaks=[]
    for k in range(5):
        tube=bpy.data.curves.new('Airflow stroke','CURVE')
        tube.dimensions='3D'
        tube.bevel_depth=.020 if k in (1,3) else .014
        tube.bevel_resolution=1
        spline=tube.splines.new('POLY')
        spline.points.add(13)
        tube.materials.append(mist)
        o=bpy.data.objects.new('Airflow',tube)
        bpy.context.collection.objects.link(o)
        streaks.append((o,spline.points))
    crumbs=[]
    for k in range(46):
        x=rng.uniform(-2.9,.16)
        y=rng.choice([.25,.78,-.25])+rng.uniform(-.025,.025)
        size=rng.uniform(.022,.046)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=size)
        ob=bpy.context.object
        ob.scale=(1,.65,.64)
        ob.data.materials.append(bpy.data.materials['Citrus' if k%4==0 else 'PBT ivory' if k%3==0 else 'Ink'])
        crumbs.append((ob,x,y,rng.uniform(.21,.56),rng.uniform(-1.3,1.3)))
    def ease(q):
        q=min(1,max(0,q))
        return q*q*(3-2*q)
    camera=scene.camera
    # One long sweep, recoil, then a pass along the closer row.
    def place(t):
        enter=ease(t/1.03)
        first=ease((t-.88)/2.2)
        return_pass=ease((t-3.05)/1.36)
        exit_move=ease((t-5.02)/.98)
        tilt=radians(-43-10*enter+5*first-6*return_pass+9*exit_move)
        rot=Euler((radians(8+4*sin(t*1.4)),tilt,radians(6*sin(t*1.27))),'XYZ')
        nozzle=Vector((1.2-1.57*enter-1.65*first+1.53*return_pass+.77*exit_move,
                       .63-.42*first-.76*return_pass+.52*exit_move,
                       2.3-.79*enter+.075*cos(3.8*t)+.66*exit_move))
        # See model() for the root offset and turned nozzle geometry.
        tip=rot.to_matrix()@Vector((-1.985+.37,0,Z+.25))
        root.rotation_euler=rot
        root.location=nozzle-tip
        axis=rot.to_matrix()@Vector((-1,0,0))
        ray=nozzle+axis*((.68-nozzle.z)/axis.z)
        strength=ease((t-.65)*4)*ease((5.35-t)*4)
        for idx,(ob,points) in enumerate(streaks):
            phase=(2.12*t+idx*.189)%1
            spread=idx-2
            ob.hide_render=not (.65<t<5.35)
            for j,v in enumerate(points):
                a=(j/13)*.53+phase*1.53-.53
                f=max(0.,min(1,a))
                v.radius=max(.0001,strength*max(0,sin(j*pi/13))**.52*min(1,(1-f)*6,f*6))
                u=1-(1-min(f*1.27,1.))**1.55
                d=Vector((-.93,.14*spread,.27))*(max(0,f-.42)/.58)**2
                pos=nozzle+(ray-nozzle)*u+d
                pos.y+=spread*(.082+.10*u)+.022*sin(6*u+5*t+idx)
                pos.z+=.017*spread
                v.co=(*pos,1)
        for ob,x,y,h,v in crumbs:
            delay=(1.12+max(0,(-x-.69)*.62) if y>0 else 3.25+max(0,(x+2.42)*.53))+.15*v
            gone=t-delay
            prog=max(0,gone)
            ob.location=(x-prog*(3.7+3*h),y+v*prog,.637+prog*(h*6-4.05*prog))
            ob.rotation_euler=(prog*10,v*prog*18,prog*9)
            ob.hide_render=gone>1.1
        focus=Vector((nozzle.x*.63+1.00,nozzle.y*.48,2.08+.44*(1-enter)+.3*exit_move))
        az=radians(-18+7*t)
        el=radians(18+11*first-4*return_pass)
        dist=17.38-2.24*enter+2*exit_move
        camera.location=focus+Vector((sin(az)*cos(el),-cos(az)*cos(el),sin(el)))*dist
        camera.rotation_euler=(focus-camera.location).to_track_quat('-Z','Y').to_euler()
        camera.data.dof.focus_distance=dist-.3
    for i in range(144):
        scene.frame_set(i+1)
        place(i/24)
        scene.render.filepath=str(out/f'{i:04d}.png')
        bpy.ops.render.render(write_still=True)



def encode_usage(path, dest):
    """Only use the verified local encoder from the production runtime."""
    import subprocess
    import imageio_ffmpeg
    binaries=Path(imageio_ffmpeg.__file__).resolve().parent/'binaries'
    exe=next((f for f in binaries.glob('ffmpeg-*') if f.is_file() and not f.is_symlink()),None)
    if exe is None:
        raise RuntimeError('三维演示片缺少本地视频组件。')
    subprocess.run([str(exe),'-nostdin','-v','error','-xerror','-framerate','24',
                    '-start_number','0','-i',str(path/'%04d.png'),'-frames:v','144',
                    '-vf','hqdn3d=1.15:1:2:2,format=yuv420p','-codec:v','libx264',
                    '-threads','4','-crf','17','-preset','medium','-movflags','+faststart',
                    '-an','-metadata','title=Air duster concept - simulated keyboard demonstration',
                    '-n',str(dest)],check=True,timeout=180)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--frames',type=int,default=24)
    parser.add_argument('--size',type=int,default=512)
    parser.add_argument('--samples',type=int,default=4)
    parser.add_argument('--still-size',type=int,default=1080)
    parser.add_argument('--keyboard',action='store_true',help='Also render a 6 s illustrative keyboard pass')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    out=args.out.expanduser()
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        parser.error('Choose a new or empty directory.')
    if not (0<=args.frames<=180 and 128<=args.size<=2048 and 1<=args.samples<=128 and 128<=args.still_size<=3000):
        parser.error('Unsupported render settings.')
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    root=model()
    scene,plane=studio(args)
    bpy.ops.object.select_all(action='DESELECT')
    for o in parts+[root]:
        o.select_set(True)
    bpy.context.view_layer.objects.active=root
    bpy.context.view_layer.update()
    bpy.ops.export_scene.gltf(filepath=str(out/'product.glb'),export_format='GLB',use_selection=True,
                export_animations=False,export_cameras=False,export_lights=False,export_apply=True,export_extras=True)
    scene.render.resolution_x=scene.render.resolution_y=args.still_size
    scene.cycles.samples=max(args.samples,3)
    scene.render.filepath='//hero.png'
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'product.blend'),compress=True,check_existing=False)
    stills={'hero':0,'nozzle':31,'side':-29,'rear':-91}
    for name,angle in stills.items():
        root.rotation_euler.z=radians(angle)
        scene.render.filepath=str(out/(name+'.png'))
        bpy.ops.render.render(write_still=True)
    # Remove the low-opacity haze left by the denoiser on empty rays.
    # Keep the original fractional alpha at the actual silhouette.
    tree=scene.node_tree
    tree.nodes.clear()
    source=tree.nodes.new('CompositorNodeRLayers')
    mask=tree.nodes.new('CompositorNodeMath')
    mask.operation='GREATER_THAN'
    mask.inputs[1].default_value=.07
    matte=tree.nodes.new('CompositorNodeSetAlpha')
    matte.mode='APPLY'
    out_node=tree.nodes.new('CompositorNodeComposite')
    tree.links.new(source.outputs['Alpha'],mask.inputs[0])
    tree.links.new(source.outputs['Image'],matte.inputs[0])
    tree.links.new(mask.outputs[0],matte.inputs[1])
    tree.links.new(matte.outputs[0],out_node.inputs['Image'])
    scene.render.dither_intensity=0
    plane.hide_render=True
    scene.cycles.samples=args.samples
    scene.render.resolution_x=scene.render.resolution_y=args.size
    angles=[round(i*360/args.frames,6) for i in range(args.frames)]
    if angles:
        (out/'frames').mkdir()
    for i,angle in enumerate(angles):
        root.rotation_euler.z=radians(angle)
        scene.render.filepath=str(out/'frames'/f'{i+1:04d}.png')
        bpy.ops.render.render(write_still=True)
        if i==0:
            shutil.copyfile(scene.render.filepath,out/'front.png')
    data=dict(template='jetfan',category='other',kind='original unbranded cordless turbo fan',unit='relative',
              illustration=True,note=NOTE,frames=args.frames,size=args.size,samples=args.samples,
              first_frame=1,arc=360,angles=angles,frame_pattern='frames/%04d.png',stills=list(stills),
              still_size=args.still_size,blender=bpy.app.version_string)
    if args.keyboard:
        # Create the set only after the product-only model and turntable exports.
        # Do not put background geometry or animated props in product.glb.
        with tempfile.TemporaryDirectory(dir=out,prefix='usage-') as tmp:
            usage_animation(scene,root,Path(tmp))
            encode_usage(Path(tmp),out/'usage.mp4')
        data['usage']=dict(file='usage.mp4',scene='keyboard',frames=144,fps=24,width=960,height=540,
                           illustration=True,note='键盘与手持吹尘器使用场景的三维示意，气流和碎屑运动均为模拟，未实测。')
    (out/'recipe.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
