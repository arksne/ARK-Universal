"""Build a full-volume EEVEE preview without changing any effect or shader."""
import bpy,sys,json,hashlib,time
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new output')
def fx():
 return {o.name:(o.type,o.data.name if o.data else None,tuple(m.name if m else None for m in o.data.materials) if o.data and hasattr(o.data,'materials') else (),o.hide_render) for o in bpy.data.collections['VFX'].objects}
before=fx()
S.render.engine='BLENDER_EEVEE';e=S.eevee;e.taa_samples=12;e.taa_render_samples=24;e.volumetric_tile_size='4';e.volumetric_samples=96;e.use_volume_custom_range=True;e.volumetric_start=.1;e.volumetric_end=12
# Do not use CPU Cycles on file opening. Full fire remains active.
for sc in bpy.data.screens:
 for a in sc.areas:
  if a.type=='VIEW_3D':
   v=a.spaces.active;v.shading.type='RENDERED';v.shading.use_scene_lights=True;v.shading.use_scene_world=True;v.overlay.show_overlays=False
   v.region_3d.view_perspective='CAMERA'
S.frame_set(j.get('open_frame',24));bpy.context.view_layer.update()
S['ARK21_PROFILE']='full FX GPU preview (not Cycles equivalent)'
if before!=fx():raise ValueError('effect change')
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
renders=[]
for frame in j.get('test_frames',[]):
 S.frame_set(frame);S.render.resolution_x=S.render.resolution_y=480;S.render.resolution_percentage=100
 path=safe('ready21_frame_'+str(frame)+'.png')
 if path.exists():raise ValueError('new render required')
 S.render.filepath=str(path);t=time.perf_counter();bpy.ops.render.render(write_still=True);renders.append({'frame':frame,'file':path.name,'sha256':sha(path),'seconds':time.perf_counter()-t})
r={'pass':True,'input_sha256':h,'source_sha256':oh,'output':j['output'],'effect_objects':len(before),'volumes':sum(x[0]=='VOLUME' for x in before.values()),'effect_inventory_unchanged':True,'open_frame':j.get('open_frame',24),'renders':renders,'scope':'same full-volume effects and shaders, different renderer; no claim of visual equivalence or viewport FPS'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
