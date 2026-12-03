"""Remove only zero-area faces and wire geometry; verify surviving UV/material corners."""
import bpy,bmesh,sys,json,hashlib,collections
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
def signature(m):
 r=collections.Counter()
 for p in m.polygons:
  if p.area<1e-12:continue
  a=[tuple(round(x,7) for x in m.vertices[m.loops[i].vertex_index].co)+tuple(round(x,7) for uv in m.uv_layers for x in uv.data[i].uv) for i in p.loop_indices]
  r[(p.material_index,min(tuple(a[k:]+a[:k]) for k in range(len(a))))]+=1
 return r
rows=[]
for name in j['objects']:
 o=bpy.data.objects[name];m=o.data
 if o.type!='MESH' or m.shape_keys or o.vertex_groups:raise ValueError('rigid mesh only')
 old=signature(m);uv=list(m.uv_layers.keys());materials=[x.name if x else None for x in m.materials];bm=bmesh.new();bm.from_mesh(m)
 bad=[f for f in bm.faces if f.calc_area()<1e-12];n0=len(bad)
 bmesh.ops.delete(bm,geom=bad,context='FACES_ONLY')
 loose=[e for e in bm.edges if not e.link_faces];n1=len(loose);bmesh.ops.delete(bm,geom=loose,context='EDGES')
 isolated=[v for v in bm.verts if not v.link_edges];n2=len(isolated);bmesh.ops.delete(bm,geom=isolated,context='VERTS')
 nm=sum(not e.is_boundary and not e.is_manifold for e in bm.edges);deg=sum(f.calc_area()<1e-12 for f in bm.faces);bound=sum(e.is_boundary for e in bm.edges)
 bm.to_mesh(m);bm.free();m.update()
 if old!=signature(m) or uv!=list(m.uv_layers.keys()) or materials!=[x.name if x else None for x in m.materials]:raise ValueError('surface data changed')
 rows.append({'name':name,'removed_zero_area_faces':n0,'removed_loose_edges':n1,'removed_isolated_vertices':n2,'remaining_bad_edges':nm,'remaining_degenerate':deg,'boundary_edges':bound,'remaining_faces_uv_material_exact':True,'pass':nm==0 and deg==0})
if not all(x['pass'] for x in rows):raise ValueError('unresolved non-manifold faces')
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':True,'input_sha256':h,'source_sha256':oh,'objects':rows,'scope':'conservative rigid mesh cleanup; no hole filling or self-intersection guarantee'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
