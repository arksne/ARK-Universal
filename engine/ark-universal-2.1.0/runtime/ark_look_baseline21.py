"""Read-only actual saved-scene EEVEE look benchmark, no mesh transfer."""
import bpy,sys,json,hashlib,time,math
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job root')
 return p
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['report'])
if out.exists():raise ValueError('new report')
S.render.engine='BLENDER_EEVEE';e=S.eevee
if j.get('use_baseline_eevee'):
 e.taa_samples=12;e.taa_render_samples=24;e.volumetric_tile_size='4';e.volumetric_samples=96;e.use_volume_custom_range=True;e.volumetric_start=.1;e.volumetric_end=12
settings={k:getattr(e,k) for k in ('taa_samples','taa_render_samples','volumetric_tile_size','volumetric_samples','use_volume_custom_range','volumetric_start','volumetric_end')}
res=int(j.get('resolution',640))
if not 384<=res<=1024:raise ValueError('resolution')
S.render.resolution_x=S.render.resolution_y=res;S.render.resolution_percentage=100;S.render.image_settings.file_format='PNG'
cam=S.camera;original=(cam.matrix_world.copy(),cam.data.type,cam.data.ortho_scale,cam.data.lens)
def bounds(names):
 dg=bpy.context.evaluated_depsgraph_get();pts=[]
 for name in names:
  o=bpy.data.objects[name].evaluated_get(dg)
  pts.extend(o.matrix_world@Vector(c) for c in o.bound_box)
 lo=Vector(tuple(min(v[i] for v in pts) for i in range(3)));hi=Vector(tuple(max(v[i] for v in pts) for i in range(3)))
 return lo,hi
def settings_camera():return {'matrix_world':[list(r) for r in cam.matrix_world],'type':cam.data.type,'ortho_scale':cam.data.ortho_scale,'lens':cam.data.lens,'resolution':[res,res]}
views=[]
for q in j['views']:
 f=int(q['frame']);S.frame_set(f);bpy.context.view_layer.update()
 if q['kind']=='hero':
  cam.matrix_world,cam.data.type,cam.data.ortho_scale,cam.data.lens=original
 else:
  lo,hi=bounds(q['objects']);center=(lo+hi)*.5+Vector(q.get('aim_offset',[0,0,0]));d=Vector(q['direction']).normalized()
  cam.location=center+d*5;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=max(hi-lo)*float(q['scale_factor'])
 bpy.context.view_layer.update()
 path=safe(q['file'])
 if path.exists():raise ValueError('new render')
 S.render.filepath=str(path);t=time.perf_counter();bpy.ops.render.render(write_still=True);sec=time.perf_counter()-t
 views.append({'id':q['id'],'frame':f,'file':q['file'],'sha256':sha(path),'seconds':sec,'camera':settings_camera(),'kind':q['kind']})
# Audit actual volumes and collections, and snapshot scene look parameters
vol=[]
for o in S.objects:
 if o.type=='VOLUME':
  p=Path(bpy.path.abspath(o.data.filepath));vol.append({'name':o.name,'source_file':str(p),'exists':p.is_file(),'sequence':o.data.is_sequence,'duration':o.data.frame_duration})
lights=[{'name':o.name,'type':o.data.type,'energy':o.data.energy,'color':list(o.data.color),'matrix':[list(r) for r in o.matrix_world]} for o in S.objects if o.type=='LIGHT']
colls={c.name:len(c.objects) for c in bpy.data.collections}
if sha(src)!=h:raise ValueError('source changed')
report={'pass':bool(views) and all(x['exists'] for x in vol),'source_sha256':h,'source_path':str(src),'renderer':S.render.engine,'settings':settings,'view_transform':S.view_settings.view_transform,'look':S.view_settings.look,'exposure':S.view_settings.exposure,'gamma':S.view_settings.gamma,'collections':colls,'volumes':vol,'lights':lights,'views':views,'scope':'actual renders of immutable scene; no likeness claim, frame times not viewport FPS'}
with out.open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
print({'pass':report['pass'],'views':[(v['id'],v['seconds']) for v in views],'volumes':len(vol)},flush=True)
if not report['pass']:sys.exit(1)
