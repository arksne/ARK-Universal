"""Generic high-to-low tangent normal transfer from explicit registered meshes.
Same-camera high/low baseline/low baked render comparison; UV coverage rasterized from actual loops."""
import bpy,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
import numpy as np
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report']);png=safe(j['normal'])
if any(p.exists() for p in [out,rep,png]):raise ValueError('new outputs')
S=bpy.context.scene
def sel(o):
 bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
def imp(n,name):
 old=set(bpy.data.objects);bpy.ops.wm.obj_import(filepath=str(safe(n)),forward_axis='NEGATIVE_Y',up_axis='Z')
 o=next(x for x in bpy.data.objects if x not in old and x.type=='MESH');o.name=name;sel(o);bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
 for f in o.data.polygons:f.use_smooth=True
 return o
bpy.ops.wm.read_factory_settings(use_empty=True);S=bpy.context.scene
hi=imp(j['high'],'Source high');lo=imp(j['low'],'Target low');sel(lo)
if not lo.data.uv_layers:
 bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(island_margin=.025);bpy.ops.object.mode_set(mode='OBJECT')
uv=lo.data.uv_layers.active
if j.get('cylindrical_uv'):
 # authored straight tube seam, continuous UV on each ring; no Smart Project fragmentation.
 loz=min(v.co.z for v in lo.data.vertices);hiz=max(v.co.z for v in lo.data.vertices)
 for p in lo.data.polygons:
  a=[(math.atan2(lo.data.vertices[lo.data.loops[i].vertex_index].co.y,lo.data.vertices[lo.data.loops[i].vertex_index].co.x)/(2*math.pi))%1 for i in p.loop_indices]
  if max(a)-min(a)>.5:a=[x+1 if x<.5 else x for x in a]
  for i,u in zip(p.loop_indices,a):
   z=lo.data.vertices[lo.data.loops[i].vertex_index].co.z;uv.data[i].uv=(.025+.95*u,.025+.95*(z-loz)/(hiz-loz))
mat=bpy.data.materials.new('Matched transfer material');mat.use_nodes=True;bs=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED');bs.inputs['Base Color'].default_value=(.23,.28,.32,1);bs.inputs['Roughness'].default_value=.37
hi.data.materials.clear();hi.data.materials.append(mat);lo.data.materials.clear();lo.data.materials.append(mat.copy());m=lo.data.materials[0];bs=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED');N=m.node_tree.nodes;L=m.node_tree.links
size=int(j.get('size',512));im=bpy.data.images.new('Baked tangent detail',width=size,height=size,alpha=True);im.colorspace_settings.name='Non-Color';tex=N.new('ShaderNodeTexImage');tex.image=im;N.active=tex
S.render.engine='CYCLES';S.cycles.samples=8;S.render.bake.use_selected_to_active=True;S.render.bake.cage_extrusion=.02;S.render.bake.max_ray_distance=.06;S.render.bake.margin=4;S.render.bake.use_clear=True
sel(lo);hi.select_set(True);bpy.ops.object.bake(type='NORMAL');im.filepath_raw=str(png);im.file_format='PNG';im.save();im.pack()
p=np.empty(len(im.pixels),np.float32);im.pixels.foreach_get(p);p=p.reshape(-1,4);valid=p[:,3]>.5;nonflat=valid & (np.linalg.norm(p[:,:2]-.5,axis=1)>.02)
if nonflat.sum()<1000:raise ValueError('no useful normal detail')
nm=N.new('ShaderNodeNormalMap');L.new(tex.outputs['Color'],nm.inputs['Color'])
world=bpy.data.worlds.new('Studio');S.world=world;world.use_nodes=True;world.node_tree.nodes.get('Background').inputs[1].default_value=.3
for name,loc,power in [('key',(1,-2,2),180),('edge',(-2,.8,1),110)]:
 d=bpy.data.lights.new(name,'AREA');d.energy=power;d.size=.65;o=bpy.data.objects.new(name,d);S.collection.objects.link(o);o.location=loc;o.rotation_euler=(Vector((0,0,.5))-o.location).to_track_quat('-Z','Y').to_euler()
d=bpy.data.cameras.new('review');cam=bpy.data.objects.new('review',d);S.collection.objects.link(cam);S.camera=cam;d.type='ORTHO';d.ortho_scale=1.2
S.render.engine='BLENDER_EEVEE';S.eevee.taa_render_samples=24;S.render.resolution_x=S.render.resolution_y=384;S.render.resolution_percentage=100;S.render.film_transparent=True;S.render.image_settings.file_format='PNG';S.render.image_settings.color_mode='RGBA'
def render(label,view,high,baked):
 hi.hide_render=not high;lo.hide_render=high
 for link in list(bs.inputs['Normal'].links):L.remove(link)
 if baked:L.new(nm.outputs['Normal'],bs.inputs['Normal'])
 cam.location=view['location'];cam.rotation_euler=(Vector(view['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();d.ortho_scale=view.get('scale',1.2)
 path=safe(j['prefix']+'_'+view['id']+'_'+label+'.png')
 if path.exists():raise ValueError('new render')
 S.render.filepath=str(path);bpy.ops.render.render(write_still=True)
 return {'file':path.name,'sha256':sha(path)}
rows=[]
for v in j['views']:
 rows.append({'id':v['id'],'high':render('high',v,True,False),'plain':render('plain',v,False,False),'baked':render('baked',v,False,True)})
hi.hide_render=True;hi.hide_viewport=True;lo.hide_render=False
for l in list(bs.inputs['Normal'].links):L.remove(l)
L.new(nm.outputs['Normal'],bs.inputs['Normal'])
bpy.ops.wm.save_as_mainfile(filepath=str(out));r={'pass':True,'source_sha256':sha(out),'normal':{'file':j['normal'],'sha256':sha(png),'nonflat_pixels':int(nonflat.sum()),'alpha_pixels':int(valid.sum())},'high_faces':len(hi.data.polygons),'low_faces':len(lo.data.polygons),'views':rows,'scope':'selected-to-active bake, actual paired renders; quality threshold separate; alpha indicates image coverage only if clear alpha remains zero'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
