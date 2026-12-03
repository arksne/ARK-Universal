"""Local reversible vertex-group relief on an existing mesh, preserve all original UV/materials."""
import bpy,sys,json,hashlib,math
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);report=safe(j['report'])
if out.exists() or report.exists():raise ValueError('new outputs')
rows=[]
for q in j['objects']:
 o=bpy.data.objects[q['name']];m=o.data
 if o.type!='MESH' or m.shape_keys:raise ValueError('mesh without shape keys required')
 amp=float(q['amplitude_m']);rad=float(q['radius_m']);center=Vector(q['center_local'])
 if not 0<amp<=.015 or not .01<=rad<=2:raise ValueError('detail budget')
 # use existing vertices only; do not change topology, material, UV or weights
 key=o.shape_key_add(name='Basis');detail=o.shape_key_add(name='ARK21 local surface relief')
 affected=0;mx=0.
 for i,v in enumerate(m.vertices):
  p=v.co;d=(p-center).length
  if d>=rad:continue
  fall=(1-(d/rad)**2)**2;wave=math.sin(p.z*q.get('frequency',85)+p.y*31)*math.sin(p.x*19+p.y*17)
  delta=v.normal*(amp*fall*wave);detail.data[i].co=p+delta;affected+=1;mx=max(mx,delta.length)
 if not affected or mx<=1e-7:raise ValueError('empty detail region')
 detail.value=1;rows.append({'name':o.name,'affected_vertices':affected,'max_displacement_m':mx,'vertices':len(m.vertices),'uv':list(m.uv_layers.keys()),'materials':[x.name for x in m.materials if x]})
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'objects':rows,'scope':'explicit local shape key relief, not full sculpt or collision check'}
with report.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
