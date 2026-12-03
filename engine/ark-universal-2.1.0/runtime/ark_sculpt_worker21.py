"""Layered nondestructive sculpt on production mesh + local high-density sculpt source."""
import bpy,bmesh,sys,json,hashlib,math
import numpy as np
from pathlib import Path
from mathutils import Vector
from mathutils.kdtree import KDTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_sculpt21 import sculpt
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
if not 1<=len(j['objects'])<=10:raise ValueError('object budget')
def geometry(m):
 return np.array([tuple(v.co) for v in m.vertices]),np.array([tuple(v.normal) for v in m.vertices]),np.array([tuple(e.vertices) for e in m.edges])
def signature(o):
 m=o.data;return hashlib.sha256(repr(([(tuple(f.vertices),f.material_index) for f in m.polygons],[(u.name,[tuple(x.uv) for x in u.data]) for u in m.uv_layers],[(v.index,[(g.group,g.weight) for g in v.groups]) for v in m.vertices],[x.name if x else None for x in m.materials],[(x.name,x.type) for x in o.modifiers])).encode()).hexdigest()
def fx():
 return sorted((o.name,o.type,o.data.name if o.data else '',o.hide_render) for o in bpy.data.collections.get('VFX',[]).objects) if bpy.data.collections.get('VFX') else []
fx0=fx()
def render(label):
 paths=[]
 for v in j.get('views',[]):
  S.frame_set(v.get('frame',24));cam=S.camera;cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=v['scale']
  S.render.engine='BLENDER_EEVEE';S.eevee.taa_render_samples=24;S.render.resolution_x=S.render.resolution_y=480;S.render.resolution_percentage=100
  path=safe(j['prefix']+'_'+label+'_'+v['id']+'.png')
  if path.exists():raise ValueError('new image')
  S.render.filepath=str(path);bpy.ops.render.render(write_still=True);paths.append({'id':v['id'],'file':path.name,'sha256':sha(path)})
 return paths
cam=S.camera;old=(S.render.engine,S.eevee.taa_render_samples,S.render.resolution_x,S.render.resolution_y,S.render.resolution_percentage,S.render.filepath,S.frame_current,cam.matrix_world.copy(),cam.data.type,cam.data.ortho_scale)
before=render('before')
S.frame_set(1);rows=[]
for q in j['objects']:
 o=bpy.data.objects[q['name']]
 if o.type!='MESH' or o.data.users!=1:raise ValueError('unique mesh required')
 m=o.data;sig=signature(o);v,n,e=geometry(m);base=v.copy()
 if m.shape_keys:
  if not m.shape_keys.use_relative:raise ValueError('relative keys required')
  basis=m.shape_keys.reference_key
 else:basis=o.shape_key_add(name='Basis')
 layers=[];cumulative=v.copy()
 for layer in q['layers']:
  name='ARK Sculpt | '+layer['id']
  if name in m.shape_keys.key_blocks:raise ValueError('existing layer')
  result,r=sculpt(cumulative,n,e,layer['strokes'],max_displacement=q.get('max_displacement',.025))
  if not r['pass'] or not r['changed_vertices']:raise ValueError('invalid/empty sculpt '+name)
  k=o.shape_key_add(name=name,from_mix=False);k.relative_key=basis
  coords=base+(result-cumulative);k.data.foreach_set('co',coords.ravel());k.value=1.;cumulative=result;layers.append({'id':layer['id'],**r})
 if np.linalg.norm(cumulative-base,axis=1).max()>q.get('max_displacement',.025):raise ValueError('total displacement')
 if signature(o)!=sig:raise ValueError('topology UV weights or modifiers changed')
 rows.append({'object':o.name,'vertices':len(v),'layers':layers,'base_topology_uv_weights_materials_preserved':True,'max_total_displacement_m':float(np.linalg.norm(cumulative-base,axis=1).max())})
 if q.get('high'):
  # A separate unrigged source for baking: retain the actual source mesh with UV attributes.
  high=q['high'];d=m.copy();ob=bpy.data.objects.new('ARK Sculpt source | '+o.name,d)
  coll=bpy.data.collections.get('ARK Sculpt Sources')
  if not coll:coll=bpy.data.collections.new('ARK Sculpt Sources');S.collection.children.link(coll)
  coll.objects.link(ob);ob.matrix_world=o.matrix_world.copy();ob.hide_render=True;ob.hide_set(True)
  if d.shape_keys:ob.shape_key_clear()
  d.vertices.foreach_set('co',cumulative.ravel());d.update()
  bm=bmesh.new();bm.from_mesh(d);c=Vector(high['center']);radius=float(high['radius'])
  es=[ed for ed in bm.edges if ((ed.verts[0].co+ed.verts[1].co)/2-c).length<radius]
  if not es or len(es)>10000:raise ValueError('adaptive region budget')
  bmesh.ops.subdivide_edges(bm,edges=es,cuts=int(high.get('cuts',1)),use_grid_fill=True)
  bm.normal_update();bm.to_mesh(d);bm.free();d.update()
  vv,nn,ee=geometry(d);res,rr=sculpt(vv,nn,ee,high['strokes'],max_displacement=high.get('max_displacement',.005))
  if not rr['pass'] or not rr['changed_vertices']:raise ValueError('high relief')
  d.vertices.foreach_set('co',res.ravel());d.update()
  rows[-1]['high_source']={'name':ob.name,'before_vertices':len(v),'after_vertices':len(vv),'selected_edges':len(es),'uv_layers':list(d.uv_layers.keys()),'relief':rr,'hidden_in_production':True}
bpy.context.view_layer.update()
after=render('after')
S.render.engine,S.eevee.taa_render_samples,S.render.resolution_x,S.render.resolution_y,S.render.resolution_percentage,S.render.filepath,frame,mat,ct,scale=old
cam.matrix_world=mat;cam.data.type=ct;cam.data.ortho_scale=scale;S.frame_set(frame)
if fx()!=fx0:raise ValueError('effects changed')
S['ARK_SCULPT']='layered shape keys, separate high source'
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'output':j['output'],'objects':rows,'effects_unchanged':len(fx0),'before':before,'after':after,'scope':'explicit authored brush layers in original topology, separate local high mesh, not automatic anatomical interpretation or complete high-to-low bake of this scene'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
