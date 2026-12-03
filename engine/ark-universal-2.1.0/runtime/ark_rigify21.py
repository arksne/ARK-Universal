"""Use installed Rigify, preserve original meta rig. Optional authored joint overrides.
No preference writes, no third-party add-on download."""
import bpy,addon_utils,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
bpy.ops.wm.read_factory_settings(use_empty=True);addon_utils.enable('rigify',default_set=True,persistent=False)
if 'rigify' not in bpy.context.preferences.addons:raise ValueError('Rigify not available')
bpy.ops.object.armature_human_metarig_add();meta=bpy.context.object;meta.name='ARK21 Human metarig'
overrides=j.get('joints',{})
if overrides:
 bpy.ops.object.mode_set(mode='EDIT')
 for name,q in overrides.items():
  b=meta.data.edit_bones[name];b.head=q['head'];b.tail=q['tail']
  if b.length<.001:raise ValueError('zero bone')
 bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.pose.rigify_generate();rig=bpy.context.object
props=['upper_arm_parent.L','upper_arm_parent.R','thigh_parent.L','thigh_parent.R']
if any(n not in rig.pose.bones or 'IK_FK' not in rig.pose.bones[n] for n in props):raise ValueError('missing IK/FK limbs')
S=bpy.context.scene;S.frame_end=24
# Exercise each control property and observe evaluated deform bone motion.
rows=[]
for control,effector,defbone in [('upper_arm_parent.L','hand_ik.L','DEF-forearm.L'),('upper_arm_parent.R','hand_ik.R','DEF-forearm.R'),('thigh_parent.L','foot_ik.L','DEF-shin.L'),('thigh_parent.R','foot_ik.R','DEF-shin.R')]:
 pb=rig.pose.bones[control];pb['IK_FK']=0.;rig.update_tag();S.frame_set(1);bpy.context.view_layer.update()
 e=rig.pose.bones[effector];old=e.location.copy()
 def tip():
  dg=bpy.context.evaluated_depsgraph_get();return rig.evaluated_get(dg).pose.bones[defbone].tail.copy()
 a=tip();e.location=old+Vector((.025,.01,.035));rig.update_tag();bpy.context.view_layer.update();b=tip()
 e.location=old;pb['IK_FK']=1.;rig.update_tag();bpy.context.view_layer.update()
 if (a-b).length<.005:raise ValueError('IK control unresponsive '+control)
 rows.append({'limb':control,'ik_control':effector,'deform_motion_m':(a-b).length,'switch_property':True})
 pb['IK_FK']=0.
rig.update_tag();bpy.context.view_layer.update()
S['ARK21_RIG_SOURCE']='Installed Rigify; full body controls, meta preserved'
bpy.ops.wm.save_as_mainfile(filepath=str(out))
r={'pass':True,'source_sha256':sha(out),'metarig_bones':len(meta.data.bones),'rig_bones':len(rig.data.bones),'deform_bones':sum(b.use_deform for b in rig.data.bones),'limbs':rows,'scope':'full humanoid Rigify control skeleton; no skin binding or arbitrary pose matching in this worker'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
