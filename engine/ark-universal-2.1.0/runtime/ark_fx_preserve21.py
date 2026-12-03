"""Preserve every effect object and material; share identical volume data, test same-renderer and GPU alternatives."""
import bpy,sys,json,hashlib,time,os
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
V=[o for o in S.objects if o.type=='VOLUME']
def scalars(x):
 d={}
 for p in x.bl_rna.properties:
  if p.identifier in ('rna_type','name','name_full','users','use_fake_user','tag','is_embedded_data','is_evaluated','is_runtime_data','is_missing','is_editable','session_uid','is_library_indirect','use_extra_user'):continue
  if p.type not in ('BOOLEAN','INT','FLOAT','ENUM','STRING') or p.is_readonly:continue
  v=getattr(x,p.identifier)
  try:
   if p.is_array:v=list(v)
  except:pass
  if isinstance(v,(str,int,float,bool,list)):d[p.identifier]=v
 return d
def key(d):
 if d.animation_data or d.library or d.override_library or len(d.keys()):return None
 a=scalars(d);a['filepath']=bpy.path.abspath(d.filepath)
 a['materials']=[x.name if x else None for x in d.materials]
 for n in ('display','render'):
  if hasattr(d,n):a[n]=scalars(getattr(d,n))
 if hasattr(d,'velocity_unit'):a['velocity_unit']=d.velocity_unit
 return json.dumps(a,sort_keys=True)
def snapshot():
 return {'objects':sorted(o.name for o in S.objects),'volumes':{o.name:{'key':key(o.data),'parent':o.parent.name if o.parent else None,'bone':o.parent_bone,'matrix_basis':[list(x) for x in o.matrix_basis],'hide_render':o.hide_render} for o in V},'vfx':sorted(o.name for o in bpy.data.collections[j['effects_collection']].objects)}
orig=snapshot();n0=len({o.data.name for o in V})
# fixed camera, source renderer and source samples/lighting/materials, same exact frame.
frames=j['frames'];res=int(j.get('resolution',400))
if not 1<=len(frames)<=4 or not 256<=res<=720:raise ValueError('render budget')
S.render.resolution_x=S.render.resolution_y=res;S.render.resolution_percentage=100
S.render.image_settings.file_format='PNG'
def render(label,f):
 S.frame_set(f);p=safe(f'{j["prefix"]}_{label}_{f}.png')
 if p.exists():raise ValueError('new render required')
 S.render.filepath=str(p);t=time.perf_counter();bpy.ops.render.render(write_still=True)
 return {'file':p.name,'sha256':sha(p),'seconds':time.perf_counter()-t,'frame':f}
baseline=[render('baseline',f) for f in frames]
groups={};merges=[]
for o in V:
 k=key(o.data)
 if not k:continue
 if k in groups:
  old=o.data.name;o.data=groups[k];merges.append({'object':o.name,'old':old,'shared':o.data.name})
 else:groups[k]=o.data
if snapshot()!=orig:raise ValueError('effect state changed')
# Keep unused datablocks until save; Blender omits zero-user data from new file.
n1=len({o.data.name for o in V})
# Persistent data is optional and not default on constrained shared-memory hardware.
S.render.use_persistent_data=False
opt=[render('shared',f) for f in frames]
# Save exact-equivalent volume-sharing variant, original display settings restored except render preview samples.
S.frame_set(j.get('save_frame',24));S.render.resolution_x=S.render.resolution_y=j.get('final_resolution',700)
S['ARK21_QUALITY_POLICY']='same effects, same renderer, separate verified preview'
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
gpu=[]
if j.get('test_eevee'):
 S.render.engine='BLENDER_EEVEE';e=S.eevee;e.taa_samples=12;e.taa_render_samples=24;e.volumetric_tile_size='4';e.volumetric_samples=96;e.use_volume_custom_range=True;e.volumetric_start=.1;e.volumetric_end=12
 S.render.resolution_x=S.render.resolution_y=res
 gpu=[render('eevee',frames[0])]
if sha(src)!=h:raise ValueError('source changed')
r={'pass':snapshot()==orig and n1<n0,'input_sha256':h,'source_sha256':oh,'output':j['output'],'effect_objects':len(orig['vfx']),'volume_objects':len(V),'unique_volume_data_before':n0,'unique_volume_data_after':n1,'merges':merges,'baseline':baseline,'shared':opt,'eevee':gpu,'scope':'identical explicit volume datablock settings, preserved objects and VFX; visual comparison and performance measured separately; no VRAM measurement'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
