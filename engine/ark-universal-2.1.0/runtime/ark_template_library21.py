"""Import licensed full-body template by exact object ID; preserve quad topology and UV.
Optional bounded anisotropic size change of base mesh; no arbitrary reference inference."""
import bpy,sys,json,hashlib,collections
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
source=Path(__file__).resolve().parents[1]/'templates/blender-studio/human-base-meshes-bundle-v1.4.1/human_base_meshes_bundle.blend'
bpy.ops.wm.read_factory_settings(use_empty=True)
name=j['object']
if name not in ['GEO-body_male_realistic','GEO-body_female_realistic','GEO-body_male_stylized','GEO-body_female_stylized']:raise ValueError('approved template ID')
with bpy.data.libraries.load(str(source),link=False) as (a,b):
 if name not in a.objects:raise ValueError('template absent')
 b.objects=[name]
o=b.objects[0];bpy.context.scene.collection.objects.link(o);bpy.context.view_layer.update()
m=o.data;quads=sum(len(p.vertices)==4 for p in m.polygons)
# Exact base connectivity and UV hash; store named library assets intact, no automatic destructive changes.
def topology():
 return hashlib.sha256(repr([(tuple(p.vertices),p.material_index) for p in m.polygons]).encode()).hexdigest()
def uv():
 return hashlib.sha256(repr([(q.name,[tuple(x.uv) for x in q.data]) for q in m.uv_layers]).encode()).hexdigest()
before=(topology(),uv());dims0=list(o.dimensions);factor=j.get('scale',[1,1,1])
if len(factor)!=3 or any(not .8<=x<=1.2 for x in factor):raise ValueError('bounded scale')
o.scale=factor;bpy.context.view_layer.update();after=(topology(),uv())
if before!=after or quads/len(m.polygons)<.95:raise ValueError('template topology')
o['ARK_SOURCE']='Blender Studio Human Base Meshes v1.4.1 CC0';bpy.ops.wm.save_as_mainfile(filepath=str(out))
r={'pass':True,'source_sha256':sha(out),'library_sha256':sha(source),'object':name,'vertices':len(m.vertices),'faces':len(m.polygons),'quads':quads,'uv_layers':list(m.uv_layers.keys()),'modifiers':[x.type for x in o.modifiers],'topology_preserved':before==after,'dimensions_before_m':dims0,'dimensions_after_m':list(o.dimensions),'scope':'licensed full-body quad template import and bounded object scale; not automatic retopology of unknown scan, not verified skinning'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
