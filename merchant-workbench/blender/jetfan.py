"""Original unbranded cordless turbo fan study. Blender 4.5 Python, no external assets."""
import argparse
import json
import os
from math import pi, sin, cos, radians, copysign
from pathlib import Path
import shutil
import sys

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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--frames',type=int,default=24)
    parser.add_argument('--size',type=int,default=512)
    parser.add_argument('--samples',type=int,default=4)
    parser.add_argument('--still-size',type=int,default=1080)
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
    (out/'recipe.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
