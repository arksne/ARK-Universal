"""Non-destructive preview LOD using explicit allowlist; preserve source mesh, UV and rig."""
import bpy,sys,json,hashlib,math,time,statistics
from pathlib import Path
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists() or out.suffix!='.blend':raise ValueError('new output')
frames=j.get('frames',[1,24,72,120,168,192]);views=j['views']
if not 2<=len(frames)<=24 or not 1<=len(views)<=6:raise ValueError('budget')
res=int(j.get('resolution',640))
if not 256<=res<=1024:raise ValueError('resolution')
cam=S.camera
def tris():
 dg=bpy.context.evaluated_depsgraph_get();d={}
 for o in S.objects:
  if o.type in ('MESH','CURVE'):
   ev=o.evaluated_get(dg);m=ev.to_mesh();m.calc_loop_triangles();d[o.name]=len(m.loop_triangles);ev.to_mesh_clear()
 return d
def config(v):
 S.frame_set(v.get('frame',24));cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=v['scale'];bpy.context.view_layer.update()
def render(v,key):
 p=safe(v[key])
 if p.exists() or p.suffix!='.png':raise ValueError('new render')
 config(v);S.render.filepath=str(p);t=time.perf_counter();bpy.ops.render.render(write_still=True)
 return {'file':v[key],'sha256':sha(p),'seconds':time.perf_counter()-t}
S.render.engine='BLENDER_EEVEE';S.render.resolution_x=S.render.resolution_y=res;S.render.resolution_percentage=100
S.eevee.taa_render_samples=24;S.render.film_transparent=True
# Ground is excluded from comparison to ensure silhouette is measured, not floor.
for name in j.get('exclude_render',[]):bpy.data.objects[name].hide_render=True
S.frame_set(frames[0]);before=tris()
before_r=[render(v,'before') for v in views]
candidates=[];names=j['objects']
if not names or len(names)>100 or len(set(names))!=len(names):raise ValueError('object allowlist')
for name in names:
 o=bpy.data.objects[name]
 if o.type!='MESH' or o.vertex_groups or o.data.shape_keys or o.animation_data or o.constraints or any(m.type=='ARMATURE' for m in o.modifiers):raise ValueError('protected mesh '+name)
 # Use the maximum projected bbox size across supplied views, conservative screen coverage.
 sizes=[]
 for v in views:
  config(v);q=[world_to_camera_view(S,cam,o.matrix_world@Vector(x)) for x in o.bound_box]
  sizes.append(max(max(x.x for x in q)-min(x.x for x in q),max(x.y for x in q)-min(x.y for x in q))*res)
 px=max(sizes);ratio=float(j.get('large_ratio',.65) if px>=180 else j.get('small_ratio',.35))
 if not .15<=ratio<=1:raise ValueError('ratio')
 m=o.modifiers.new('ARK reversible preview LOD','DECIMATE');m.ratio=ratio
 candidates.append({'object':name,'ratio':ratio,'projected_bbox_px':px,'base_vertices':len(o.data.vertices),'uv_layers':[u.name for u in o.data.uv_layers]})
S.frame_set(frames[0]);after=tris()
after_r=[render(v,'after') for v in views]
# restore original floor visibility only for saved display; comparisons isolated.
for name in j.get('exclude_render',[]):bpy.data.objects[name].hide_render=False
S.render.film_transparent=False;config(views[0]);S['ARK_PROFILE']='adaptive_preview'
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':sum(after.values())<sum(before.values()),'input_sha256':h,'source_sha256':oh,'output':j['output'],'before_triangles':sum(before.values()),'after_triangles':sum(after.values()),'candidates':candidates,'views':[{'id':v['id'],'before':a,'after':b,'asset_sha256':oh} for v,a,b in zip(views,before_r,after_r)],'scope':'explicit non-rigged objects; modifier-based camera-budget LOD, conservative bbox not actual visible area; same-camera renders, separate appearance gate needed'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print({k:v for k,v in r.items() if k!='candidates'},flush=True)
if not r['pass']:sys.exit(1)
