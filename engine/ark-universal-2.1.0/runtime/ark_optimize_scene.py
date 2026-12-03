"""Versioned, explicit static batch optimization and render profile. Never edit source."""
import bpy,sys,json,time,hashlib,statistics,collections,math
from pathlib import Path
from mathutils import Vector,Matrix
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath).resolve();h=sha(src);S=bpy.context.scene
report=safe(j['report']);out=safe(j['output'])
if out==src or out.suffix!='.blend' or report.suffix!='.json' or out.exists() or report.exists():raise ValueError('new outputs')
profile=j.get('profile','preview')
if profile not in ('edit','preview','final'):raise ValueError('profile')
frames=j.get('frames',[1,24,48,72,120,168,192])
if not 2<=len(frames)<=24:raise ValueError('frame sample budget')
def inventory():
 dg=bpy.context.evaluated_depsgraph_get();tri=0;by=collections.Counter()
 for o in S.objects:
  by[o.type]+=1
  if o.type in ('MESH','CURVE'):
   ev=o.evaluated_get(dg);me=ev.to_mesh()
   if me:
    me.calc_loop_triangles();tri+=len(me.loop_triangles);ev.to_mesh_clear()
 return {'objects':len(S.objects),'evaluated_triangles':tri,'types':dict(by),'volume_objects':by['VOLUME']}
def timing():
 times=[]
 for f in frames:
  t=time.perf_counter();S.frame_set(f);bpy.context.view_layer.update();times.append((time.perf_counter()-t)*1000)
 return {'median_ms':statistics.median(times),'max_ms':max(times),'samples':len(times),'scope':'headless scene evaluation, not interactive FPS'}
def render(n):
 p=safe(n)
 if p.exists() or p.suffix!='.png':raise ValueError('new png')
 S.frame_set(j.get('render_frame',24));S.render.resolution_x=S.render.resolution_y=int(j.get('resolution',480));S.render.resolution_percentage=100
 S.render.filepath=str(p);t=time.perf_counter();bpy.ops.render.render(write_still=True)
 return {'file':n,'seconds':time.perf_counter()-t,'sha256':sha(p)}
S.frame_set(frames[0]);bpy.context.view_layer.update()
before=inventory();before_time=timing();renders={}
if j.get('before_render'):renders['before']=render(j['before_render'])
S.frame_set(frames[0]);bpy.context.view_layer.update()
if profile in ('preview','edit'):
 S.render.engine='BLENDER_EEVEE';e=S.eevee;e.taa_samples=8 if profile=='edit' else 12;e.taa_render_samples=24;e.use_shadow_jitter_viewport=False;e.shadow_ray_count=1;e.shadow_step_count=4;e.shadow_resolution_scale=.5;e.use_volumetric_shadows=False
 if profile=='edit':e.taa_samples=4
 for sc in bpy.data.screens:
  for a in sc.areas:
   if a.type=='VIEW_3D':
    v=a.spaces.active;v.shading.type='SOLID' if profile=='edit' else 'RENDERED';v.shading.color_type='MATERIAL';v.shading.use_scene_lights=True;v.shading.use_scene_world=True;v.overlay.show_overlays=False
 # No automatic volume deletion: require explicitly authored lightweight replacement first.
 if profile=='preview' and before['volume_objects']>int(j.get('max_volumes',2)):
  raise ValueError('heavy VDB scene: supply authored preview FX or use edit/final')
else:
 S.render.engine='CYCLES';S.cycles.device='CPU';S.cycles.use_denoising=True
prefixes=j.get('batch_prefixes',[]);collname=j.get('batch_collection')
if len(prefixes)>40 or (prefixes and not collname) or any(not isinstance(x,str) or not x for x in prefixes):raise ValueError('explicit batch scope required')
if profile=='final' and prefixes:raise ValueError('no destructive batching for final')
groups=collections.defaultdict(list)
if prefixes:
 for o in bpy.data.collections[collname].objects:
  if not o.name.startswith(tuple(prefixes)):continue
  if o.type not in ('MESH','CURVE') or not o.parent or o.parent_type!='OBJECT' or o.children or o.animation_data or o.constraints or o.vertex_groups or (o.type=='MESH' and o.data.shape_keys) or len(o.data.materials)!=1 or any(m.type not in ('BEVEL','WEIGHTED_NORMAL') for m in o.modifiers):continue
  mat=o.data.materials[0]
  if not mat:continue
  # UV or object-specific texture coordinates are not guaranteed preserved; explicit opt-in for procedural parts.
  groups[(o.parent.name,mat.name)].append(o)
batches=[];dg=bpy.context.evaluated_depsgraph_get()
for (pn,mn),obs in sorted(groups.items()):
 if len(obs)<3:continue
 par=bpy.data.objects[pn];inv=par.matrix_world.inverted();vv=[];ff=[];smooth=[];original_names=[]
 for ob in obs:
  ev=ob.evaluated_get(dg);me=ev.to_mesh()
  if not me:raise ValueError('evaluation failed')
  T=inv@ev.matrix_world;base=len(vv);vv.extend(tuple(T@v.co) for v in me.vertices)
  ff.extend(tuple(base+k for k in p.vertices) for p in me.polygons);smooth.extend(p.use_smooth for p in me.polygons);ev.to_mesh_clear();original_names.append(ob.name)
 if len(vv)>2_000_000:raise ValueError('batch vertex budget')
 n='ARK Batch | '+pn+' | '+mn;me=bpy.data.meshes.new(n);me.from_pydata(vv,[],ff);me.update();me.materials.append(bpy.data.materials[mn])
 for p,b in zip(me.polygons,smooth):p.use_smooth=b
 o=bpy.data.objects.new(n,me);bpy.data.collections[collname].objects.link(o);o.parent=par;o.matrix_parent_inverse=Matrix.Identity(4);o.matrix_basis=Matrix.Identity(4)
 bpy.context.view_layer.update()
 # Check exact transformed batch vertex locations in parent frame before deleting source copy.
 err=max((Vector(x)-v.co).length for x,v in zip(vv,me.vertices))
 if err>1e-5:raise ValueError('batch coordinate drift')
 for ob in obs:bpy.data.objects.remove(ob,do_unlink=True)
 batches.append({'name':n,'parent':pn,'merged_objects':len(obs),'vertices':len(vv),'faces':len(ff),'max_local_vertex_error_m':err,'source_names':original_names})
 dg=bpy.context.evaluated_depsgraph_get()
S.frame_set(frames[0]);bpy.context.view_layer.update();after=inventory();after_time=timing()
S.frame_set(j.get('render_frame',24))
# Preserve source paths and actual material shading; no settings saved globally.
S['ARK_PROFILE']=profile;S['ARK_SOURCE_SHA256']=h
bpy.ops.wm.save_as_mainfile(filepath=str(out));newhash=sha(out)
if j.get('after_render'):renders['after']=render(j['after_render'])
if sha(src)!=h:raise ValueError('source modified')
r={'pass':True,'source_sha256':h,'output_sha256':newhash,'output':j['output'],'profile':profile,'before':before,'after':after,'evaluation_before':before_time,'evaluation_after':after_time,'batches':batches,'renders':renders,'scope':'explicit rigid same-parent batches; no rig/animation edits; procedural object coordinates and custom normals may differ; inspect images, no interactive FPS claim'}
with report.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(json.dumps({k:v for k,v in r.items() if k!='batches'}),flush=True)
