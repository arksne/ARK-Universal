"""Native Blender cloth sewing from explicit 2D pattern pieces, loose seam edges, mesh collision.
Preserves flat-pattern UVs and saves a fitted mesh plus original simulated panel object."""
import bpy,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
bpy.ops.wm.read_factory_settings(use_empty=True);S=bpy.context.scene;S.render.fps=24;S.frame_end=int(j.get('frames',32))
if not 12<=S.frame_end<=100:raise ValueError('frame budget')
# Explicit source mesh, not analytic collider.
bpy.ops.wm.obj_import(filepath=str(safe(j['body'])),forward_axis='NEGATIVE_Y',up_axis='Z');body=bpy.context.selected_objects[0];body.name='Garment fitting body'
bpy.context.view_layer.objects.active=body;bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
body.modifiers.new('Body collision','COLLISION');body.collision.thickness_outer=.0015
verts=[];faces=[];uv=[];pins=[];offset={};seams=[]
for p in j['panels']:
 off=len(verts);offset[p['id']]=(off,len(p['pattern']));verts.extend(p['initial']);uv.extend(p['pattern']);faces.extend(tuple(off+i for i in f) for f in p['faces']);pins.extend(off+i for i in p.get('pins',[]))
for q in j['seams']:
 a,n=offset[q['a']];b,m=offset[q['b']]
 for i,k in q['pairs']:
  if not 0<=i<n or not 0<=k<m:raise ValueError('seam index')
  seams.append((a+i,b+k))
if not seams or len(verts)>3000:raise ValueError('panel budget')
m=bpy.data.meshes.new('Flat cut panels and seam springs');m.from_pydata(verts,seams,faces);m.update();o=bpy.data.objects.new('Native sewn garment',m);S.collection.objects.link(o)
# Rest patterns stored as literal per-corner UVs in meters; keep non-overlapping atlas as separate layer if required later.
lay=m.uv_layers.new(name='PatternMeters')
for p in m.polygons:
 for li in p.loop_indices:lay.data[li].uv=uv[m.loops[li].vertex_index]
vg=o.vertex_groups.new(name='Temporary fitting pins');vg.add(pins,1,'REPLACE')
cloth=o.modifiers.new('Sewing and cloth dynamics','CLOTH');c=cloth.settings;c.use_sewing_springs=True;c.sewing_force_max=20;c.vertex_group_mass=vg.name;c.quality=8;c.mass=.25;c.tension_stiffness=30;c.compression_stiffness=30;c.shear_stiffness=20;c.bending_stiffness=.4
cc=cloth.collision_settings;cc.use_collision=True;cc.distance_min=.002;cc.collision_quality=4;cc.use_self_collision=True;cc.self_distance_min=.001
cloth.point_cache.frame_start=1;cloth.point_cache.frame_end=S.frame_end
mat=bpy.data.materials.new('Sewn fabric');mat.diffuse_color=(.045,.10,.13,1);o.data.materials.append(mat)
def vertices():
 dg=bpy.context.evaluated_depsgraph_get();e=o.evaluated_get(dg);me=e.to_mesh();v=np.array([tuple(x.co) for x in me.vertices],float);e.to_mesh_clear();return v
S.frame_set(1);bpy.context.view_layer.update();initial=vertices();history=[]
for f in range(1,S.frame_end+1):
 S.frame_set(f);bpy.context.view_layer.update();v=vertices()
 if not np.isfinite(v).all():raise ValueError('nonfinite cloth')
 seam=max(np.linalg.norm(v[a]-v[b]) for a,b in seams);history.append({'frame':f,'max_seam_gap_m':float(seam)})
# Collision measurement at final state using actual collider surface nearest normals.
dg=bpy.context.evaluated_depsgraph_get();tree=BVHTree.FromObject(body,dg);v=vertices();depth=[]
for pos in v:
 p,n,idx,dist=tree.find_nearest(Vector(pos))
 if p is not None:depth.append(max(0,-(Vector(pos)-p).dot(n)))
penetration=max(depth,default=0)
# Materialize fitted panel mesh without deleting original simulation.
ev=o.evaluated_get(dg);fit=bpy.data.meshes.new_from_object(ev,preserve_all_data_layers=True,depsgraph=dg);fitob=bpy.data.objects.new('Fitted sewn panels (editable snapshot)',fit);S.collection.objects.link(fitob)
# hide dynamic original only in viewport/render for easy static edit; retain its full settings.
o.hide_render=True;o.hide_set(True)
bpy.context.view_layer.objects.active=fitob;fitob.select_set(True);body.hide_render=True
ok=history[-1]['max_seam_gap_m']<=j.get('seam_tolerance',.009) and penetration<=j.get('penetration_tolerance',.003) and len(fit.uv_layers)>0
bpy.ops.wm.save_as_mainfile(filepath=str(out))
r={'pass':bool(ok),'source_sha256':sha(out),'panels':list(offset),'seam_pairs':len(seams),'frames':S.frame_end,'vertices':len(fit.vertices),'self_collision_enabled':bool(cc.use_self_collision),'sewing_springs_enabled':bool(c.use_sewing_springs),'max_final_seam_gap_m':history[-1]['max_seam_gap_m'],'max_final_mesh_penetration_m':float(penetration),'max_displacement_m':float(np.linalg.norm(v-initial,axis=1).max()),'uv_layers':list(fit.uv_layers.keys()),'history':history,'scope':'native cloth fitting, explicit panels and body mesh, evaluated sequential frames and final vertex-nearest signed surface check; no full continuous mesh/self collision proof; snapshot, not persisted animation cache'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print({k:v for k,v in r.items() if k!='history'},flush=True)
if not ok:sys.exit(1)
