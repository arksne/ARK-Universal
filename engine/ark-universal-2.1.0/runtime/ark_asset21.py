"""Read-only scene integrity audit, type-aware boundary requirements, texture inventory."""
import bpy,bmesh,sys,json,hashlib
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['report']);src=Path(bpy.data.filepath);h=sha(src)
if out.exists():raise ValueError('new report')
rows=[]
names=[s['name'] for s in j['objects']]
if not names or len(names)!=len(set(names)):raise ValueError('unique nonempty object inventory required')
for spec in j['objects']:
 o=bpy.data.objects.get(spec['name'])
 if not o or o.type!='MESH':rows.append({'name':spec['name'],'pass':False,'issue':'missing mesh'});continue
 m=o.data;bm=bmesh.new();bm.from_mesh(m)
 b=sum(e.is_boundary for e in bm.edges);nm=sum(not e.is_manifold and not e.is_boundary for e in bm.edges);deg=sum(f.calc_area()<1e-12 for f in bm.faces);bm.free()
 uv=list(m.uv_layers.keys());mats=[x.name if x else None for x in m.materials]
 ok=len(m.vertices)>0 and len(m.polygons)>0 and nm==0 and deg==0 and (b==0 if spec.get('closed') else b<=spec.get('max_boundary',100000)) and set(spec.get('uv',[]))<=set(uv) and set(spec.get('materials',[]))<=set(mats)
 rows.append({'name':o.name,'pass':ok,'boundary_edges':b,'nonmanifold_nonboundary':nm,'degenerate':deg,'uv':uv,'materials':mats,'vertices':len(m.vertices),'faces':len(m.polygons)})
images=[]
for im in bpy.data.images:
 if im.size[0] and im.size[1]:
  images.append({'name':im.name,'width':im.size[0],'height':im.size[1],'channels':im.channels,'packed':bool(im.packed_file),'uncompressed_mip_estimate_bytes':int(im.size[0]*im.size[1]*max(im.channels,1)*(4 if im.is_float else 1)*4/3)})
r={'pass':bool(rows) and all(x['pass'] for x in rows),'source_sha256':h,'objects':rows,'images':images,'scope':'read-only topology and slot/UV presence; no exact texture-content or preservation guarantee'}
with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
