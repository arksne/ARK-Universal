"""Configurable gas bake on authored emitter; actual VDB cache and rendered review."""
import bpy,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job root')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
blend,report,cache,png=[safe(j[k]) for k in ['output','report','cache','render']]
if len({blend,report,cache,png})!=4 or any(x.exists() for x in [blend,report,cache,png]) or blend.suffix!='.blend' or report.suffix!='.json' or png.suffix!='.png':raise ValueError('new outputs')
frames=int(j.get('frames',16));res=int(j.get('resolution',40));fuel=float(j.get('fuel',1.3));rad=float(j.get('emitter_radius',.16));dim=Vector(j.get('domain_dimensions',[1.1,1.1,1.6]));pos=Vector(j.get('emitter_location',[0,0,.20]))
if not 8<=frames<=48 or not 24<=res<=64 or not .1<=fuel<=3 or not .02<=rad<=.4 or any(not .3<=x<=4 for x in dim) or not all(math.isfinite(x) for x in pos):raise ValueError('gas budget')
bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene;s.frame_start=1;s.frame_end=frames;s.render.fps=24
bpy.ops.mesh.primitive_uv_sphere_add(radius=rad,location=pos);em=bpy.context.object;em.name='ARK authored fire source';f=em.modifiers.new('Fuel and smoke','FLUID');f.fluid_type='FLOW';f.flow_settings.flow_type='BOTH';f.flow_settings.flow_behavior='INFLOW';f.flow_settings.fuel_amount=fuel;f.flow_settings.density=.6;em.hide_render=True
bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,dim.z/2));d=bpy.context.object;d.name='ARK gas domain';d.dimensions=dim;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
m=d.modifiers.new('Mantaflow','FLUID');m.fluid_type='DOMAIN';ds=m.domain_settings;ds.domain_type='GAS';ds.resolution_max=res;ds.cache_type='MODULAR';ds.cache_frame_start=1;ds.cache_frame_end=frames;ds.cache_directory=str(cache)
ds.use_adaptive_domain=False
mat=bpy.data.materials.new('Physically sampled fire volume');mat.use_nodes=True;n=mat.node_tree.nodes;L=mat.node_tree.links;n.clear();p=n.new('ShaderNodeVolumePrincipled');p.inputs['Density'].default_value=1.4;p.inputs['Blackbody Intensity'].default_value=2.0;p.inputs['Temperature'].default_value=1100;out=n.new('ShaderNodeOutputMaterial');L.new(p.outputs['Volume'],out.inputs['Volume']);d.data.materials.append(mat)
bpy.context.view_layer.objects.active=d;s.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(blend));bpy.ops.fluid.bake_data()
vdb=sorted(x for x in cache.rglob('*.vdb') if x.is_file() and x.stat().st_size>0 and 'data' in x.relative_to(cache).parts)
s.frame_set(frames)
# separate studio camera for rendering baked gas
camd=bpy.data.cameras.new('Fire review');cam=bpy.data.objects.new('Fire review',camd);s.collection.objects.link(cam);s.camera=cam
cam.location=(3,-4,2);cam.rotation_euler=(Vector((0,0,dim.z*.42))-cam.location).to_track_quat('-Z','Y').to_euler();camd.type='ORTHO';camd.ortho_scale=dim.z*1.2
world=bpy.data.worlds.new('Dark review world');s.world=world;world.use_nodes=True;world.node_tree.nodes.get('Background').inputs[0].default_value=(.008,.011,.017,1)
s.render.engine='CYCLES';s.cycles.samples=16;s.cycles.use_denoising=True;s.render.resolution_x=480;s.render.resolution_y=480;s.render.resolution_percentage=100;s.render.image_settings.file_format='PNG'
s.render.filepath=str(png);bpy.ops.render.render(write_still=True)
bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(blend))
r={'pass':len(vdb)>=frames,'source_sha256':sha(blend),'frames_requested':frames,'vdb_files':len(vdb),'cache_bytes':sum(x.stat().st_size for x in vdb),'resolution':res,'render':{'file':j['render'],'sha256':sha(png)},'scope':'authored spherical gas source with actual cache and one rendered frame, not cinematic fire acceptance'}
with report.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
