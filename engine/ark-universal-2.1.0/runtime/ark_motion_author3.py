"""Append an authored eased pose clip to a saved rig, without replacing geometry or materials."""
import bpy,sys,json,hashlib,math
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;rig=bpy.data.objects[j['rig']]
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists() or rig.type!='ARMATURE':raise ValueError('new output and rig')
start,end=map(int,j['range'])
if start<=S.frame_end or not 24<=end-start<=240:raise ValueError('append bounded clip only')
curves=j['curves']
if not curves or len(curves)>30:raise ValueError('curves')
for n,keys in curves.items():
 if n not in rig.pose.bones or len(keys)<2 or keys[0][0]!=0 or keys[-1][0]!=1 or any(b[0]<=a[0] for a,b in zip(keys,keys[1:])):raise ValueError('invalid curve '+n)
 if any(len(k)!=4 or any(not math.isfinite(x) for x in k) or any(abs(x)>90 for x in k[1:]) for k in keys):raise ValueError('angle budget')
 if rig.pose.bones[n].constraints:raise ValueError('do not directly animate constrained bone')
def ease(t):return t*t*t*(10+t*(-15+6*t))
def val(keys,t):
 for a,b in zip(keys,keys[1:]):
  if a[0]<=t<=b[0]:
   f=ease((t-a[0])/(b[0]-a[0]));return [math.radians(a[i]+(b[i]-a[i])*f) for i in (1,2,3)]
 return [math.radians(x) for x in keys[-1][1:]]
# One evaluated pose per frame, key authored bones only; IK remains active.
for f in range(start,end+1):
 S.frame_set(f);t=(f-start)/(end-start)
 for n,keys in curves.items():
  b=rig.pose.bones[n];b.rotation_mode='XYZ';b.rotation_euler=val(keys,t);b.keyframe_insert('rotation_euler',frame=f,group=n)
S.frame_end=end;S.timeline_markers.new(j['name'],frame=start);S.frame_set(start)
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'clip':j['name'],'range':[start,end],'authored_bones':list(curves),'scope':'authored smooth pose timing, not mocap or automatic physical dynamics'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
