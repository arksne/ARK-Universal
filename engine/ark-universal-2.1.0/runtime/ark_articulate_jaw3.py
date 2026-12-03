"""Split explicitly classified connected components; preserve every face/UV/material; add articulated jaw."""
import bpy,bmesh,sys,json,hashlib,math,collections
from pathlib import Path
from mathutils import Vector,Quaternion
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);report=safe(j['report'])
if out.exists() or report.exists():raise ValueError('new outputs')
S.frame_set(1);bpy.context.view_layer.update()
o=bpy.data.objects[j['mesh']];rig=bpy.data.objects[j['rig']]
if o.type!='MESH' or o.parent!=rig or o.parent_type!='BONE' or o.data.shape_keys or o.vertex_groups or o.modifiers:raise ValueError('rigid parent mesh expected')
if j['jaw_name'] in bpy.data.objects or j['jaw_bone'] in rig.data.bones:raise ValueError('name already exists')
m=o.data;adj=[set() for v in m.vertices]
for e in m.edges:
 a,b=e.vertices;adj[a].add(b);adj[b].add(a)
remaining=set(range(len(adj)));comps=[]
while remaining:
 seed=remaining.pop();stack=[seed];comp=[seed]
 while stack:
  for k in adj[stack.pop()]:
   if k in remaining:remaining.remove(k);stack.append(k);comp.append(k)
 comps.append(comp)
axis=int(j.get('axis',2));cut=float(j['centroid_below']);lower=[c for c in comps if sum(m.vertices[i].co[axis] for i in c)/len(c)<cut]
if sorted([len(c) for c in lower])!=sorted(j['expected_component_sizes']):raise ValueError('component classification differs from inspected inventory')
keep=set(i for c in lower for i in c)
def sig(me):
 # Exact face-corner positions, all UV coordinates and slot indices; independent of reindexing or cyclic face start.
 result=collections.Counter()
 for p in me.polygons:
  corners=[]
  for li in p.loop_indices:
   v=me.vertices[me.loops[li].vertex_index];corners.append(tuple(round(x,7) for x in v.co)+tuple(round(x,7) for uv in me.uv_layers for x in uv.data[li].uv))
  seq=min(tuple(corners[k:]+corners[:k]) for k in range(len(corners)))
  result[(p.material_index,seq)]+=1
 return result
old_sig=sig(m);old_count=len(m.vertices);old_uv=list(m.uv_layers.keys());old_mat=[x.name for x in m.materials]
def subset(keep_indices):
 d=m.copy();bm=bmesh.new();bm.from_mesh(d);bm.verts.ensure_lookup_table()
 bmesh.ops.delete(bm,geom=[v for v in bm.verts if v.index not in keep_indices],context='VERTS')
 bm.to_mesh(d);bm.free();d.update();return d
upper=subset(set(range(old_count))-keep);lower_mesh=subset(keep)
if sig(upper)+sig(lower_mesh)!=old_sig or len(upper.vertices)+len(lower_mesh.vertices)!=old_count or any(list(x.uv_layers.keys())!=old_uv or [z.name for z in x.materials]!=old_mat for x in [upper,lower_mesh]):raise ValueError('partition changed face/UV/material evidence')
w=o.matrix_world.copy();o.data=upper
jaw=bpy.data.objects.new(j['jaw_name'],lower_mesh);o.users_collection[0].objects.link(jaw);jaw.matrix_world=w
parent_bone=o.parent_bone
bpy.ops.object.select_all(action='DESELECT');rig.select_set(True);bpy.context.view_layer.objects.active=rig
bpy.ops.object.mode_set(mode='EDIT');A=rig.data;bone=A.edit_bones.new(j['jaw_bone']);inv=rig.matrix_world.inverted();bone.head=inv@(w@Vector(j['hinge_local']));bone.tail=inv@(w@Vector(j['tail_local']));bone.parent=A.edit_bones[parent_bone];bone.use_deform=False
bpy.ops.object.mode_set(mode='OBJECT');bpy.context.view_layer.update()
jaw.parent=rig;jaw.parent_type='BONE';jaw.parent_bone=j['jaw_bone'];jaw.matrix_world=w
b=rig.pose.bones[j['jaw_bone']];b.rotation_mode='QUATERNION'
axis_arm=(rig.matrix_world.inverted().to_3x3()@w.to_3x3()@Vector((1,0,0))).normalized()
axis_b=(rig.data.bones[j['jaw_bone']].matrix_local.to_3x3().inverted()@axis_arm).normalized()
for f,deg in j['keys']:
 S.frame_set(f);b.rotation_quaternion=Quaternion(axis_b,math.radians(deg));b.keyframe_insert('rotation_quaternion',frame=f,group=j['jaw_bone'])
S.frame_set(1);bpy.context.view_layer.update()
# Verify opening direction in skull local coordinates using the same representative lower-jaw tip.
tip=Vector(j['tip_local']);a=o.matrix_world.inverted()@(jaw.matrix_world@tip)
S.frame_set(j['open_frame']);bpy.context.view_layer.update();z=o.matrix_world.inverted()@(jaw.matrix_world@tip)
if z.z>=a.z-.01:raise ValueError('opening direction or magnitude incorrect')
S.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'jaw_components':len(lower),'jaw_vertices':len(lower_mesh.vertices),'skull_vertices':len(upper.vertices),'original_vertices':old_count,'face_uv_material_partition_exact':True,'uv_layers':old_uv,'materials':old_mat,'opening_tip_displacement_local_m':list(z-a),'scope':'authored component classification and hinge, not anatomical joint collision validation'}
with report.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
