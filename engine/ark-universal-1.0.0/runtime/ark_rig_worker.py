"""Build a deforming rig on a named saved mesh, or a supplied explicit mesh. No live scene mutation."""
import bpy,sys,json,math,hashlib
from pathlib import Path
from mathutils import Vector
p=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=p.parent;j=json.loads(p.read_text(encoding='utf-8-sig'))
def safe(n):
 q=(root/n).resolve()
 if not q.is_relative_to(root):raise ValueError('path escape')
 return q
out=safe(j['output']);report=safe(j['report'])
if out==report or out.exists() or report.exists() or out.suffix.lower()!='.blend':raise ValueError('distinct new outputs')
if 'input' in j:
 src=safe(j['input'])
 if src.suffix.lower()!='.blend':raise ValueError('input format')
 bpy.ops.wm.open_mainfile(filepath=str(src))
 ob=bpy.data.objects[j['object']]
 if ob.type!='MESH' or any(m.type=='ARMATURE' for m in ob.modifiers):raise ValueError('mesh required, no existing armature')
else:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 m=bpy.data.meshes.new('Mesh');m.from_pydata(j['vertices'],[],j['faces']);m.update();ob=bpy.data.objects.new(j.get('object','Body'),m);bpy.context.scene.collection.objects.link(ob)
if len(ob.data.vertices)==0 or len(ob.data.vertices)>200000:raise ValueError('mesh budget')
bones=j['bones'];names=[b['name'] for b in bones]
if not 1<=len(bones)<=256 or len(set(names))!=len(names) or any(not n for n in names):raise ValueError('bone names')
s=bpy.context.scene
arm=bpy.data.armatures.new('ARK Skeleton');rig=bpy.data.objects.new('ARK Rig',arm);s.collection.objects.link(rig);rig.matrix_world=ob.matrix_world.copy()
for o in bpy.context.selected_objects:o.select_set(False)
rig.select_set(True);bpy.context.view_layer.objects.active=rig;bpy.ops.object.mode_set(mode='EDIT')
for b in bones:
 eb=arm.edit_bones.new(b['name']);eb.head=b['head'];eb.tail=b['tail']
 if eb.length<1e-6:raise ValueError('zero length bone')
for b in bones:
 if b.get('parent'):
  if b['parent']==b['name'] or b['parent'] not in names:raise ValueError('invalid parent')
  arm.edit_bones[b['name']].parent=arm.edit_bones[b['parent']]
bpy.ops.object.mode_set(mode='OBJECT')
if len(arm.bones)!=len(bones):raise ValueError('bone count')
weights=j['weights']
if len(weights)!=len(ob.data.vertices):raise ValueError('one row per vertex')
groups=[ob.vertex_groups.new(name=n) for n in names]
for vi,row in enumerate(weights):
 if len(row)!=len(names) or any(not math.isfinite(w) or w<0 for w in row) or abs(sum(row)-1)>1e-5 or sum(w>0 for w in row)>4:raise ValueError('invalid weights')
 for g,w in zip(groups,row):
  if w>0:g.add([vi],w,'REPLACE')
md=ob.modifiers.new('ARK volume preserving skin','ARMATURE');md.object=rig;md.use_deform_preserve_volume=True
clips=j.get('clips',[]);ranges=[]
for clip in clips:
 if rig.animation_data:rig.animation_data.action=None
 for bone in rig.pose.bones:bone.rotation_mode='QUATERNION';bone.rotation_quaternion=(1,0,0,0);bone.location=(0,0,0)
 for k in clip['keys']:
  b=rig.pose.bones[k['bone']];f=int(k['frame'])
  if not 1<=f<=10000:raise ValueError('frame range')
  if 'quaternion' in k:
   x,y,z,w=k['quaternion'];b.rotation_quaternion=(w,x,y,z);b.rotation_quaternion.normalize();b.keyframe_insert('rotation_quaternion',frame=f,group=b.name)
  if 'location' in k:b.location=k['location'];b.keyframe_insert('location',frame=f,group=b.name)
 action=rig.animation_data.action;action.name=clip['name'];action.use_fake_user=True;ranges.append((action,rig.animation_data.action_slot))
if ranges:
 ad=rig.animation_data;ad.action=None;track=ad.nla_tracks.new();track.name='ARK Clips';cursor=1
 for action,slot in ranges:
  st=track.strips.new(action.name,cursor,action)
  if slot:st.action_slot=slot
  cursor=math.ceil(st.frame_end)+1
 s.frame_start=1;s.frame_end=cursor-1
else:s.frame_start=s.frame_end=1
n=0;bad=[];maxdisp=0
for f in range(s.frame_start,s.frame_end+1):
 s.frame_set(f);dg=bpy.context.evaluated_depsgraph_get();ev=ob.evaluated_get(dg);m=ev.to_mesh()
 for v in m.vertices:
  if not all(math.isfinite(x) for x in v.co):bad.append([f,v.index])
  if v.index<len(ob.data.vertices):maxdisp=max(maxdisp,(v.co-ob.data.vertices[v.index].co).length)
 ev.to_mesh_clear();n+=1
s.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(out))
r={'pass':not bad,'frames_checked':n,'bones':len(arm.bones),'vertices':len(ob.data.vertices),'actions':len(ranges),'nla_strips':len(ranges),'max_deformation_m':maxdisp,'nonfinite':bad[:100],'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'scope':'authored skeleton and supplied normalized weights; no automatic semantic anatomy or collision proof'}
report.write_text(json.dumps(r,indent=2));print(r)
if not r['pass']:sys.exit(1)
