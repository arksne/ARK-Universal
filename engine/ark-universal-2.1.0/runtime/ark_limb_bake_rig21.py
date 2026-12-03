"""Rig and selected-to-active normal baking on an authored limb quad cage.
Inputs are mesh OBJ produced by anatomical_loops. Output is actual Blender scene."""
import bpy,sys,json,math,hashlib
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report']);normal=safe(j['normal']);preview=safe(j['preview'])
if any(x.exists() for x in [out,rep,normal,preview]):raise ValueError('new outputs')
bpy.ops.wm.read_factory_settings(use_empty=True);S=bpy.context.scene;S.render.fps=24
def select(o):
 bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
def import_obj(n,name):
 old=set(bpy.data.objects);bpy.ops.wm.obj_import(filepath=str(safe(n)),forward_axis='NEGATIVE_Y',up_axis='Z');o=next(x for x in bpy.data.objects if x not in old and x.type=='MESH');o.name=name;select(o);bpy.ops.object.transform_apply(location=True,rotation=True,scale=True);return o
low=import_obj(j['low'],'Anatomical quad limb');high=import_obj(j['high'],'High resolution skin');select(low)
bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(island_margin=.025);bpy.ops.object.mode_set(mode='OBJECT')
mat=bpy.data.materials.new('Baked skin microdetail');mat.use_nodes=True;low.data.materials.append(mat);N=mat.node_tree.nodes;L=mat.node_tree.links;bs=next(x for x in N if x.type=='BSDF_PRINCIPLED');bs.inputs['Base Color'].default_value=(.19,.073,.04,1);bs.inputs['Roughness'].default_value=.48
im=bpy.data.images.new('High to low tangent normal',width=256,height=256,alpha=False);im.colorspace_settings.name='Non-Color';node=N.new('ShaderNodeTexImage');node.image=im;N.active=node
S.render.engine='CYCLES';S.cycles.samples=8;S.render.bake.use_selected_to_active=True;S.render.bake.cage_extrusion=.025;S.render.bake.max_ray_distance=.08;S.render.bake.margin=6
select(low);high.select_set(True);bpy.ops.object.bake(type='NORMAL');im.filepath_raw=str(normal);im.file_format='PNG';im.save();im.pack()
# Read actual pixels: normal map must contain nonuniform covered pixels.
import numpy as np
p=np.empty(len(im.pixels),np.float32);im.pixels.foreach_get(p);p=p.reshape(-1,4);valid=p[:,2]>.4
if valid.sum()<500 or np.std(p[valid,:2])<.002:raise ValueError('empty or flat normal bake')
nm=N.new('ShaderNodeNormalMap');L.new(node.outputs['Color'],nm.inputs['Color']);L.new(nm.outputs['Normal'],bs.inputs['Normal'])
high.hide_render=True;high.hide_viewport=True
# 3 chains: FK, IK and deform. Explicit switch. Straight rest axis Z.
A=bpy.data.armatures.new('ARK21 IK FK');rig=bpy.data.objects.new('ARK21 Rig',A);S.collection.objects.link(rig);select(rig);bpy.ops.object.mode_set(mode='EDIT')
for tag in ['FK','IK','DEF']:
 for i,(h,t) in enumerate([((0,0,0),(0,0,.5)),((0,0,.5),(0,0,1))]):
  b=A.edit_bones.new(tag+str(i));b.head=h;b.tail=t;b.use_deform=tag=='DEF'
  if i:b.parent=A.edit_bones[tag+'0'];b.use_connect=True
bpy.ops.object.mode_set(mode='OBJECT')
rig['IK_FK']=0.;rig.id_properties_ui('IK_FK').update(min=0,max=1)
target=bpy.data.objects.new('IK hand target',None);S.collection.objects.link(target);target.location=(0,0,1)
con=rig.pose.bones['IK1'].constraints.new('IK');con.target=target;con.chain_count=2;con.use_stretch=False
for i in range(2):
 b=rig.pose.bones['DEF'+str(i)]
 for tag in ['FK','IK']:
  c=b.constraints.new('COPY_TRANSFORMS');c.target=rig;c.subtarget=tag+str(i);c.target_space='POSE';c.owner_space='POSE'
  if tag=='IK':
   d=c.driver_add('influence').driver;d.type='SCRIPTED';v=d.variables.new();v.name='blend';v.type='SINGLE_PROP';v.targets[0].id=rig;v.targets[0].data_path='["IK_FK"]';d.expression='blend'
for b in rig.pose.bones:b.rotation_mode='XYZ'
for v in low.data.vertices:
 z=v.co.z;t=min(1,max(0,(z-.40)/.20))
 for name,w in [('DEF0',1-t),('DEF1',t)]:
  vg=low.vertex_groups.get(name) or low.vertex_groups.new(name=name)
  if w:vg.add([v.index],w,'REPLACE')
low.parent=rig
key=low.shape_key_add(name='Basis');correct=low.shape_key_add(name='Elbow compression correction')
for v in low.data.vertices:
 z=v.co.z;w=math.exp(-((z-.5)/.085)**2)
 correct.data[v.index].co=v.co+Vector((v.co.x,v.co.y,0))*.12*w
d=correct.driver_add('value').driver;d.type='SCRIPTED';v=d.variables.new();v.name='bend';v.type='TRANSFORMS';v.targets[0].id=rig;v.targets[0].bone_target='DEF1';v.targets[0].transform_type='ROT_X';v.targets[0].transform_space='LOCAL_SPACE';d.expression='min(1,abs(bend)/1.2)'
md=low.modifiers.new('Deformation rig','ARMATURE');md.object=rig;md.use_deform_preserve_volume=True
def update():
 rig.update_tag();S.frame_set(S.frame_current);bpy.context.view_layer.update()
def pose():
 dg=bpy.context.evaluated_depsgraph_get();r=rig.evaluated_get(dg);return r.pose.bones['DEF1'].tail.copy()
# Match the IK target to a known FK pose; actual endpoint must not pop at switch.
rig.pose.bones['FK0'].rotation_euler.x=-.35;rig.pose.bones['FK1'].rotation_euler.x=.9;update();fk=pose();target.location=fk
rig['IK_FK']=1.;update();ik=pose();err=(fk-ik).length
# IK solution can bend in opposite direction without a pole; endpoint only verified.
if err>.005:raise ValueError('IK/FK endpoint mismatch '+str(err))
correct_val=float(correct.value)
# Key three poses and switch at matched endpoint. No claim of arbitrary rig switching.
rig['IK_FK']=0.;rig.keyframe_insert(data_path='["IK_FK"]',frame=1);rig.keyframe_insert(data_path='["IK_FK"]',frame=12)
for i in range(2):rig.pose.bones['FK'+str(i)].keyframe_insert('rotation_euler',frame=1);rig.pose.bones['FK'+str(i)].keyframe_insert('rotation_euler',frame=12)
rig['IK_FK']=1.;rig.keyframe_insert(data_path='["IK_FK"]',frame=13);rig.keyframe_insert(data_path='["IK_FK"]',frame=36)
target.keyframe_insert('location',frame=13);target.location=(0,-.28,.86);target.keyframe_insert('location',frame=24);target.location=fk;target.keyframe_insert('location',frame=36)
S.frame_end=36;S.frame_set(24)
# Small actual review render.
world=bpy.data.worlds.new('Studio');S.world=world;world.use_nodes=True;world.node_tree.nodes.get('Background').inputs[1].default_value=.55
d=bpy.data.lights.new('Key','AREA');d.energy=160;d.size=1.5;o=bpy.data.objects.new('Key',d);S.collection.objects.link(o);o.location=(1,-2,2);o.rotation_euler=(Vector((0,0,.5))-o.location).to_track_quat('-Z','Y').to_euler()
d=bpy.data.cameras.new('Review');o=bpy.data.objects.new('Review',d);S.collection.objects.link(o);S.camera=o;d.type='ORTHO';d.ortho_scale=1.3;o.location=(1.6,-2.5,1.1);o.rotation_euler=(Vector((0,0,.5))-o.location).to_track_quat('-Z','Y').to_euler()
S.render.engine='BLENDER_EEVEE';S.eevee.taa_render_samples=16;S.render.resolution_x=S.render.resolution_y=400;S.render.resolution_percentage=100
S.render.filepath=str(preview);bpy.ops.wm.save_as_mainfile(filepath=str(out));bpy.ops.render.render(write_still=True)
r={'pass':True,'source_sha256':sha(out),'normal':{'file':j['normal'],'sha256':sha(normal),'covered_pixels':int(valid.sum()),'xy_std':float(np.std(p[valid,:2]))},'quads':sum(len(f.vertices)==4 for f in low.data.polygons),'ik_fk_endpoint_error_m':err,'corrective_value_at_switch':correct_val,'clip_frames':36,'preview':{'file':j['preview'],'sha256':sha(preview)},'scope':'actual selected-to-active tangent normal bake and two-bone rig endpoint switch; not full anatomical retopo, seamless whole-body IK/FK or corrective sculpt validation'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
