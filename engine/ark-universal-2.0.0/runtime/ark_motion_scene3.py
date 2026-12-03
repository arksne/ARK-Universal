"""Framewise audit of the actual final rig; anchored contacts, quaternion speed, loop closure and deformed edge strain."""
import bpy,sys,json,hashlib,math
import numpy as np
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;rig=bpy.data.objects[j['rig']];out=safe(j['report'])
if out.exists() or rig.type!='ARMATURE':raise ValueError('new report')
profile=safe(j['profile']);p=json.loads(profile.read_text(encoding='utf-8-sig'));clips=p['clips'];bones=j['bones'];fps=S.render.fps/S.render.fps_base
if not clips or sum(x['end']-x['start']+1 for x in clips)>1000 or not bones:raise ValueError('sample budget')
for name in j.get('exclude_viewport_collections',[]):
 for o in bpy.data.collections[name].objects:o.hide_viewport=True
def mesh(o,dg):
 e=o.evaluated_get(dg);m=e.to_mesh();v=np.empty(len(m.vertices)*3,np.float32);m.vertices.foreach_get('co',v);v=v.reshape(-1,3)
 ed=np.empty(len(m.edges)*2,np.int32);m.edges.foreach_get('vertices',ed);ed=ed.reshape(-1,2);e.to_mesh_clear();return v,ed
skin=[o for o in S.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object==rig for m in o.modifiers)]
S.frame_set(clips[0]['start']);dg=bpy.context.evaluated_depsgraph_get();base={}
for o in skin:
 v,e=mesh(o,dg);d=np.linalg.norm(v[e[:,0]]-v[e[:,1]],axis=1);mask=d>1e-7;base[o.name]=(e[mask],d[mask])
weights={}
for o in skin:
 deform={b.name for b in rig.data.bones if b.use_deform};ids={g.index for g in o.vertex_groups if g.name in deform}
 err=max(abs(sum(g.weight for g in v.groups if g.group in ids)-1) for v in o.data.vertices);weights[o.name]=err
rows=[]
for c in clips:
 hist={n:[] for n in bones};ct={q['id']:0. for q in j['contacts']};strain=[1.,1.];nonfinite=0
 for f in range(c['start'],c['end']+1):
  S.frame_set(f);dg=bpy.context.evaluated_depsgraph_get();r=rig.evaluated_get(dg)
  for n in bones:
   b=r.pose.bones[n];hist[n].append((b.matrix.to_quaternion().normalized(),b.head.copy()))
  for q in j['contacts']:
   a=bpy.data.objects[q['a']].evaluated_get(dg).matrix_world.translation;b=bpy.data.objects[q['b']].evaluated_get(dg).matrix_world.translation
   ct[q['id']]=max(ct[q['id']],(a-b).length)
  for o in skin:
   v,_=mesh(o,dg);e,d=base[o.name]
   if not np.isfinite(v).all():nonfinite+=1;continue
   ratio=np.linalg.norm(v[e[:,0]]-v[e[:,1]],axis=1)/d;strain=[min(strain[0],float(ratio.min())),max(strain[1],float(ratio.max()))]
 motion={}
 for n,v in hist.items():
  def ang(a,b):return math.degrees(2*math.acos(min(1,abs(a.dot(b)))))
  speed=[ang(a[0],b[0])*fps for a,b in zip(v,v[1:])]
  motion[n]={'max_deg_s':max(speed,default=0),'max_speed_change_deg_s2':max((abs(a-b)*fps for a,b in zip(speed,speed[1:])),default=0),'loop_deg':ang(v[0][0],v[-1][0]),'loop_head_m':(v[0][1]-v[-1][1]).length}
 ok=bool(skin) and nonfinite==0 and strain[0]>=j.get('min_strain',.65) and strain[1]<=j.get('max_strain',1.35) and all(x<=j.get('contact_m',.005) for x in ct.values()) and all(x<=1e-4 for x in weights.values()) and all(x['max_deg_s']<=j.get('max_deg_s',360) for x in motion.values())
 if c.get('loop'):ok=ok and all(x['loop_deg']<=j.get('loop_deg',2) and x['loop_head_m']<=j.get('loop_m',.01) for x in motion.values())
 rows.append({'id':c['id'],'pass':ok,'samples':c['end']-c['start']+1,'contacts_max_m':ct,'strain_range':strain,'bones':motion,'nonfinite_mesh_frames':nonfinite})
 print(c['id'],ok,flush=True)
r={'pass':all(x['pass'] for x in rows),'source_sha256':h,'profile_sha256':sha(profile),'clips':rows,'weights_max_error':weights,'scope':'actual evaluated rig and mesh edges, explicit all-frame point contacts; angular speed magnitude change not vector acceleration; no whole mesh collision or motion realism proof'}
with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
if sha(src)!=h:raise ValueError('source changed')
if not r['pass']:sys.exit(1)
