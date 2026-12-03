"""Bounded actual 3D material/shape-key repair via rendered candidates and independent views.
Explicit allowed parameters and reference images; no pixels copied into candidate or semantic guess."""
import bpy,sys,json,hashlib,math,time
import numpy as np
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
cam=S.camera;views=j['views'];train=[v for v in views if not v.get('holdout')];hold=[v for v in views if v.get('holdout')]
if not cam or not train or not hold or len(views)>6 or not 2<=len(j['candidates'])<=12:raise ValueError('view/candidate budget')
S.render.engine='BLENDER_EEVEE';S.eevee.taa_render_samples=16;S.render.resolution_x=S.render.resolution_y=int(j.get('resolution',256));S.render.resolution_percentage=100;S.render.film_transparent=True;S.render.image_settings.file_format='PNG';S.render.image_settings.color_mode='RGBA'
if not 128<=S.render.resolution_x<=512:raise ValueError('resolution')
def param(p):
 if p['type']=='material':
  mat=bpy.data.materials[p['material']];node=mat.node_tree.nodes[p['node']]
  sock=node.inputs[p['socket']]
  if sock.is_linked or p['socket'] not in ('Base Color','Roughness','Metallic','Coat Weight','Emission Strength'):raise ValueError('unsupported material socket')
  return sock,'default_value'
 if p['type']=='shape_key':
  o=bpy.data.objects[p['object']];return o.data.shape_keys.key_blocks[p['key']],'value'
 raise ValueError('allowed parameter')
params=[param(p) for p in j['parameters']]
def read(n):
 im=bpy.data.images.load(str(safe(n)),check_existing=False)
 if list(im.size)!=[S.render.resolution_x,S.render.resolution_y]:raise ValueError('reference dimensions')
 a=np.empty(len(im.pixels),np.float32);im.pixels.foreach_get(a);bpy.data.images.remove(im);return a.reshape(S.render.resolution_y,S.render.resolution_x,4)
def render(v,n):
 path=safe(n)
 if path.exists():raise ValueError('new candidate render')
 S.frame_set(v.get('frame',1));cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=v['scale'];S.render.filepath=str(path);bpy.ops.render.render(write_still=True);return {'file':n,'sha256':sha(path)}
refs={v['id']:read(v['reference']) for v in views}
def compare(v,rec):
 a=refs[v['id']];b=read(rec['file']);am=a[:,:,3]>.5;bm=b[:,:,3]>.5;mask=am&bm
 if not mask.any():raise ValueError('empty overlap')
 iou=float(mask.sum()/(am|bm).sum());mae=float(np.mean(abs(a[mask,:3]-b[mask,:3])))
 return {**rec,'id':v['id'],'iou':iou,'mean_linear_rgb_error':mae,'pass':iou>=j.get('min_iou',.97) and mae<=j.get('max_error',.035)}
def setparams(vals):
 if len(vals)!=len(params):raise ValueError('parameter count')
 for (obj,key),v in zip(params,vals):
  seq=v if isinstance(v,list) else [v]
  if not all(isinstance(x,(int,float)) and math.isfinite(x) and 0<=x<=1 for x in seq):raise ValueError('bounded parameter value')
  setattr(obj,key,v)
def rawval(obj,key):
 v=getattr(obj,key)
 return float(v) if isinstance(v,(int,float)) else list(v)
base=[rawval(o,k) for o,k in params];prefix=j['prefix']
def evaluate(vs,label):
 return [compare(v,render(v,prefix+'_'+label+'_'+v['id']+'.png')) for v in vs]
baseline=evaluate(train,'baseline');score=lambda r:sum(x['mean_linear_rgb_error']+1-x['iou'] for x in r)/len(r)
best=base;bestscore=score(baseline);bestrows=baseline;candidates=[]
for i,vals in enumerate(j['candidates']):
 setparams(vals);rows=evaluate(train,'candidate_'+str(i));s=score(rows);candidates.append({'index':i,'parameters':vals,'score':s,'views':rows})
 if s<bestscore:best=vals;bestscore=s;bestrows=rows
setparams(best);holdrows=evaluate(hold,'holdout');ok=bestscore<score(baseline) and all(x['pass'] for x in bestrows+holdrows)
if ok:
 bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
else:oh=None
if sha(src)!=h:raise ValueError('source changed')
r={'pass':ok,'input_sha256':h,'source_sha256':oh,'baseline':baseline,'selected':best,'selected_train':bestrows,'holdout':holdrows,'candidates':candidates,'before_score':score(baseline),'after_score':bestscore,'scope':'actual Blender material/shape-key candidates, fixed camera holdout not used in selection; authored parameter space, no semantic art interpretation'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print({k:v for k,v in r.items() if k!='candidates'},flush=True)
if not ok:sys.exit(1)
