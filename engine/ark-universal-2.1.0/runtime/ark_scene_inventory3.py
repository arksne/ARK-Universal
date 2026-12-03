"""Required named semantic parts in actual saved scene, explicit evidence mapping."""
import bpy,sys,json,hashlib
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
profile=safe(j['profile']);p=json.loads(profile.read_text(encoding='utf-8-sig'));out=safe(j['report'])
if out.exists():raise ValueError('new report')
rows={}
for q in p['parts']:
 names=q['objects'];found=[];missing=[]
 for n in names:
  o=bpy.data.objects.get(n)
  if o is None or o.type not in ('MESH','CURVE','VOLUME') or o.hide_render:missing.append(n);continue
  count=len(o.data.vertices) if o.type=='MESH' else 1
  if count==0:missing.append(n);continue
  found.append({'name':n,'type':o.type,'vertices':count,'materials':[m.name for m in o.data.materials if m]})
 rows[q['id']]={'pass':bool(names and not missing and len(found)>=q.get('min_count',1)),'found':found,'missing':missing,'reference':q.get('reference','unverified')}
r={'pass':bool(rows) and all(x['pass'] for x in rows.values()),'source_sha256':sha(Path(bpy.data.filepath)),'profile_sha256':sha(profile),'parts':rows,'scope':'explicit object identity, not recognition or geometric correctness'}
with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
