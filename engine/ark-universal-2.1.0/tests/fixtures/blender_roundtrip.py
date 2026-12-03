"""Blender-only fixture; builds a separate tiny animated mesh, exports GLB and measures fresh import."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Vector
root=Path(sys.argv[sys.argv.index('--')+1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2)
o=bpy.context.object;o.name='FixtureCube';o.scale=(.5,.75,1.0)
bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
o.data.uv_layers[0].name='FixtureUV'
m=bpy.data.materials.new('FixtureMaterial');m.diffuse_color=(.2,.4,.7,1);o.data.materials.append(m)
o.location=(0,0,0);o.keyframe_insert(data_path='location',frame=1)
o.location=(0,0,.25);o.keyframe_insert(data_path='location',frame=12)
scene=bpy.context.scene;scene.frame_start=1;scene.frame_end=12;scene.frame_set(1)
bpy.ops.object.camera_add(location=(4,-6,3))
camera=bpy.context.object;camera.rotation_euler=(-camera.location).to_track_quat('-Z','Y').to_euler();scene.camera=camera
bpy.ops.object.light_add(type='AREA',location=(3,-4,5));light=bpy.context.object;light.data.energy=900;light.data.shape='DISK';light.data.size=4;light.rotation_euler=(-light.location).to_track_quat('-Z','Y').to_euler()
scene.world=bpy.data.worlds.new('FixtureWorld');scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.12,.12,.12,1)
scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=4;scene.render.resolution_x=96;scene.render.resolution_y=96;scene.render.resolution_percentage=100;scene.render.image_settings.file_format='PNG'
scene.render.filepath=str(root/'fixture.png')
bpy.ops.render.render(write_still=True)
bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
bpy.ops.wm.save_as_mainfile(filepath=str(root/'source.blend'))
bpy.ops.export_scene.gltf(filepath=str(root/'fixture.glb'),export_format='GLB',use_selection=True,export_animations=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(root/'fixture.glb'))
meshes=[x for x in bpy.context.scene.objects if x.type=='MESH']
if len(meshes)!=1:raise RuntimeError('mesh count')
x=meshes[0];bpy.context.scene.frame_set(1)
dim=sorted(float(v) for v in x.dimensions)
uv=len(x.data.uv_layers);materials=[q.name for q in x.data.materials if q]
act=x.animation_data.action if x.animation_data else None
source_frame1=x.location.copy();bpy.context.scene.frame_set(12);end=x.location.copy()
# glTF may change animation start frame. Sample action range, not guessed frames.
distance=0.
if act:
 start,last=act.frame_range
 bpy.context.scene.frame_set(int(start));a=x.location.copy()
 bpy.context.scene.frame_set(int(last));distance=float((x.location-a).length)
result={'pass':all(abs(a-b)<1e-5 for a,b in zip(dim,[1,1.5,2])) and uv>0 and bool(materials) and act is not None and abs(distance-.25)<1e-4,'dimensions_m':dim,'uv_layers':uv,'materials':materials,'animation_translation':distance,'mesh_count':len(meshes),'scope':'real GLB export/reimport of bounded authored rigid animated mesh; not skinning or visual acceptance'}
(root/'roundtrip.json').write_text(json.dumps(result,allow_nan=False),encoding='utf8')
# A separate degenerate scene for negative asset-integrity verification.
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh=bpy.data.meshes.new('EmptyMesh');obj=bpy.data.objects.new('EmptyMesh',mesh);bpy.context.collection.objects.link(obj)
bpy.ops.wm.save_as_mainfile(filepath=str(root/'empty.blend'))
if not result['pass']:raise RuntimeError(str(result))
