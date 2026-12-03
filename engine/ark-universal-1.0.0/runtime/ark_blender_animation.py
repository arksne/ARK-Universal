"""Isolated real Blender rig/cloth/volumetric setup fixture, not a character generator."""
import bpy,math,sys,json,hashlib
from pathlib import Path
from mathutils import Vector
D=Path(sys.argv[sys.argv.index('--')+1]).resolve();D.mkdir(exist_ok=True,parents=True)
out=D/'rig_fixture.blend';report=D/'rig_fixture.json'
if out.exists() or report.exists():raise RuntimeError('refuse overwrite')
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene;s.frame_start=1;s.frame_end=48;s.render.fps=24
arm=bpy.data.armatures.new('DeformationSkeleton');rig=bpy.data.objects.new('ARK | Two bone rig',arm);s.collection.objects.link(rig);bpy.context.view_layer.objects.active=rig;rig.select_set(True);bpy.ops.object.mode_set(mode='EDIT')
b1=arm.edit_bones.new('upper');b1.head=(0,0,0);b1.tail=(0,0,1)
b2=arm.edit_bones.new('lower');b2.head=(0,0,1);b2.tail=(0,0,2);b2.parent=b1;b2.use_connect=True
bpy.ops.object.mode_set(mode='OBJECT')
# closed continuous quad sleeve with normalized analytical weights
vs=[];fs=[];N=32;K=41
for k in range(K):
 z=k/(K-1)*2;r=.14+.035*math.sin(math.pi*z/2)
 for j in range(N):
  a=j*2*math.pi/N;vs.append((r*math.cos(a),r*math.sin(a),z))
for k in range(K-1):
 for j in range(N):
  a=k*N+j;b=k*N+(j+1)%N;fs.append((a,b,b+N,a+N))
fs.extend([tuple(reversed(range(N))),tuple((K-1)*N+j for j in range(N))])
me=bpy.data.meshes.new('Continuous sleeve');me.from_pydata(vs,[],fs);me.update();ob=bpy.data.objects.new('Skinned sleeve',me);s.collection.objects.link(ob)
for f in me.polygons:f.use_smooth=True
g1=ob.vertex_groups.new(name='upper');g2=ob.vertex_groups.new(name='lower')
for j,v in enumerate(vs):
 t=max(0,min(1,(v[2]-.78)/.44));t=t*t*(3-2*t)
 if 1-t>0:g1.add([j],1-t,'REPLACE')
 if t>0:g2.add([j],t,'REPLACE')
md=ob.modifiers.new('Dual quaternion skin','ARMATURE');md.object=rig;md.use_deform_preserve_volume=True
# independent IK contact target
target=bpy.data.objects.new('Hand target',None);s.collection.objects.link(target);target.location=(0,0,2);target.empty_display_size=.1
con=rig.pose.bones['lower'].constraints.new('IK');con.target=target;con.chain_count=2;con.use_stretch=False
for f,p in [(1,(.15,0,1.85)),(12,(.55,0,1.60)),(24,(.9,0,1.30)),(36,(.55,0,1.60)),(48,(.15,0,1.85))]:
 target.location=p;target.keyframe_insert('location',frame=f)
target.animation_data.action.name='Reach / return'
# separate action on root rotation, retained but not active
rig.pose.bones['upper'].rotation_mode='XYZ';rig.pose.bones['upper'].rotation_euler=(0,0,0);rig.pose.bones['upper'].keyframe_insert('rotation_euler',frame=1)
rig.pose.bones['upper'].rotation_euler=(.1,0,0);rig.pose.bones['upper'].keyframe_insert('rotation_euler',frame=24)
action=rig.animation_data.action;action.name='FK sample';action.use_fake_user=True;rig.animation_data.action=None
# actual cloth simulation sample, independent from rig
bpy.ops.mesh.primitive_grid_add(x_subdivisions=13,y_subdivisions=13,size=1,location=(3,0,1.8));cloth=bpy.context.object;cloth.name='Pinned cloth fixture'
vg=cloth.vertex_groups.new(name='Pins')
for v in cloth.data.vertices:
 if v.co.y>.4:vg.add([v.index],1,'REPLACE')
cl=cloth.modifiers.new('Cloth','CLOTH');cl.settings.vertex_group_mass='Pins';cl.settings.quality=5;cl.collision_settings.use_self_collision=True;cl.point_cache.frame_start=1;cl.point_cache.frame_end=24
# volumetric setup only, not baked
bpy.ops.mesh.primitive_uv_sphere_add(radius=.16,location=(-3,0,.5));flow=bpy.context.object;flow.name='Fire emitter'
fm=flow.modifiers.new('Fire flow','FLUID');fm.fluid_type='FLOW';fm.flow_settings.flow_type='FIRE';fm.flow_settings.flow_behavior='INFLOW'
bpy.ops.mesh.primitive_cube_add(size=2,location=(-3,0,1));domain=bpy.context.object;domain.name='Fire domain (unbaked)';dm=domain.modifiers.new('Gas domain','FLUID');dm.fluid_type='DOMAIN';dm.domain_settings.domain_type='GAS';dm.domain_settings.resolution_max=32;dm.domain_settings.cache_type='REPLAY'
# prevent unbaked fluid evaluation during regression; configuration remains editable
dm.show_viewport=False;dm.show_render=False;fm.show_viewport=False;fm.show_render=False
dg=bpy.context.evaluated_depsgraph_get();errors=[];deformation=[];cloth_z=[]
for f in range(1,49):
 s.frame_set(f);bpy.context.view_layer.update();dg=bpy.context.evaluated_depsgraph_get()
 r=rig.evaluated_get(dg);tail=r.matrix_world@r.pose.bones['lower'].tail;errors.append((tail-target.matrix_world.translation).length)
 ev=ob.evaluated_get(dg);m=ev.to_mesh();deformation.append(max((v.co-Vector(vs[v.index])).length for v in m.vertices));ev.to_mesh_clear()
 if f<=24:
  ev=cloth.evaluated_get(dg);m=ev.to_mesh();cloth_z.append(min((cloth.matrix_world@v.co).z for v in m.vertices));ev.to_mesh_clear()
werr=max(abs(sum(g.weight for g in v.groups)-1) for v in ob.data.vertices)
r={'frames_checked':48,'bones':len(arm.bones),'vertices':len(me.vertices),'actions':len(bpy.data.actions),'max_weight_sum_error':werr,'max_ik_error_m':max(errors),'max_deformation_m':max(deformation),'cloth_drop_m':cloth_z[0]-min(cloth_z),'cloth_frames':24,'fire_setup':True,'fire_baked':False}
r['pass']=werr<1e-5 and r['max_ik_error_m']<.01 and r['max_deformation_m']>.1 and r['cloth_drop_m']>.02
s.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(out));r['sha256']=hashlib.sha256(out.read_bytes()).hexdigest();report.write_text(json.dumps(r,indent=2));print('ARK BLENDER',r,flush=True)
if not r['pass']:sys.exit(1)
