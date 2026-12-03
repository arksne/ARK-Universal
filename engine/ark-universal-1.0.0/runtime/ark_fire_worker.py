"""Small offline Mantaflow gas/fire cache test; local explicit output directory."""
import bpy,sys,os,json,hashlib
from pathlib import Path
D=Path(sys.argv[sys.argv.index('--')+1]).resolve();D.mkdir(exist_ok=True,parents=True)
blend=D/'fire_fixture.blend';cache=D/'fire_cache';report=D/'fire_fixture.json'
if any(x.exists() for x in [blend,cache,report]):raise ValueError('new output directory required')
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene;s.frame_start=1;s.frame_end=12;s.render.fps=24
bpy.ops.mesh.primitive_uv_sphere_add(radius=.19,location=(0,0,.45));em=bpy.context.object;em.name='ARK Fire Flow';f=em.modifiers.new('Gas emitter','FLUID');f.fluid_type='FLOW';f.flow_settings.flow_type='FIRE';f.flow_settings.flow_behavior='INFLOW';f.flow_settings.fuel_amount=1.2
bpy.ops.mesh.primitive_cube_add(size=2,location=(0,0,1));d=bpy.context.object;d.name='ARK Gas Domain';m=d.modifiers.new('Mantaflow','FLUID');m.fluid_type='DOMAIN';ds=m.domain_settings;ds.domain_type='GAS';ds.resolution_max=32;ds.cache_type='MODULAR';ds.cache_frame_start=1;ds.cache_frame_end=12;ds.cache_directory=str(cache)
mat=bpy.data.materials.new('Fire volume');mat.use_nodes=True;n=mat.node_tree.nodes;links=mat.node_tree.links;n.clear();p=n.new('ShaderNodeVolumePrincipled');p.inputs['Blackbody Intensity'].default_value=1;out=n.new('ShaderNodeOutputMaterial');links.new(p.outputs['Volume'],out.inputs['Volume']);d.data.materials.append(mat)
bpy.context.view_layer.objects.active=d;s.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(blend))
bpy.ops.fluid.bake_data()
files=[x for x in cache.rglob('*') if x.is_file()];data=[x for x in files if 'data' in x.relative_to(cache).parts and x.stat().st_size>0]
r={'pass':len(data)>0,'resolution_max':32,'frames_requested':12,'nonempty_data_files':len(data),'cache_bytes':sum(x.stat().st_size for x in files),'files':[str(x.relative_to(cache)) for x in data[:40]],'scope':'low-resolution actual cache; no photorealistic visual acceptance'}
s.frame_set(12);bpy.ops.wm.save_as_mainfile(filepath=str(blend));r['sha256']=hashlib.sha256(blend.read_bytes()).hexdigest();report.write_text(json.dumps(r,indent=2));print(r,flush=True)
if not r['pass']:sys.exit(1)
