"""Camera-distance driven reversible LOD. Explicit protected-mesh exclusions."""
import bpy,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);rep=safe(j['report']);cam=S.camera
if not cam or out.exists() or rep.exists() or out.suffix!='.blend':raise ValueError('new outputs/camera')
near,far=float(j['near_m']),float(j['far_m']);low=float(j['far_ratio'])
if not 0<near<far or not .1<=low<1:raise ValueError('range')
rows=[];original=cam.matrix_world.copy()
def triangles(o):
 dg=bpy.context.evaluated_depsgraph_get();ev=o.evaluated_get(dg);m=ev.to_mesh();m.calc_loop_triangles();n=len(m.loop_triangles);ev.to_mesh_clear();return n
for name in j['objects']:
 o=bpy.data.objects[name]
 if o.type!='MESH' or o.vertex_groups or o.data.shape_keys or o.animation_data or o.constraints or any(m.type=='ARMATURE' for m in o.modifiers):raise ValueError('protected '+name)
 # remove earlier preview-only simplification, preserve source mesh
 for m in list(o.modifiers):
  if m.name=='ARK reversible preview LOD':o.modifiers.remove(m)
 m=o.modifiers.new('ARK21 Camera LOD','DECIMATE')
 m.show_render=not bool(j.get('viewport_only',True))
 fc=m.driver_add('ratio');d=fc.driver;d.type='SCRIPTED';var=d.variables.new();var.name='dist';var.type='LOC_DIFF';var.targets[0].id=o;var.targets[1].id=cam
 d.expression=f'1.0 if dist < {near} else ({(1+low)/2} if dist < {far} else {low})'
 origin=o.matrix_world.translation.copy();direction=(cam.location-origin).normalized()
 if direction.length<.1:direction=Vector((1,0,0))
 vals=[]
 for distance in [near*.5,far*1.5]:
  cam.location=origin+direction*distance;bpy.context.view_layer.update();S.frame_set(S.frame_current);bpy.context.view_layer.update()
  vals.append({'distance_m':distance,'ratio':float(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).modifiers[m.name].ratio),'triangles':triangles(o)})
 if not vals[0]['triangles']>vals[1]['triangles']:raise ValueError('LOD did not switch '+name)
 rows.append({'name':name,'samples':vals,'source_vertices':len(o.data.vertices),'uv':list(o.data.uv_layers.keys())})
 cam.matrix_world=original;bpy.context.view_layer.update()
S['ARK_PROFILE']='camera_dynamic_preview';bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'output':j['output'],'objects':rows,'viewport_only':bool(j.get('viewport_only',True)),'scope':'distance-driven evaluated decimation, camera only (not free orbit), no hysteresis or measured FPS; source mesh preserved'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
