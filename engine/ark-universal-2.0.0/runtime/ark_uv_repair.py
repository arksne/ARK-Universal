"""Bounded UV candidate search, strict positive-area overlap audit."""
import bpy,sys,json,math,hashlib
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'ark-universal-0.6.0'/'runtime'))
from ark_uv_blender import check
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside root')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
source=Path(bpy.data.filepath);before=sha(source);out=safe(j['output']);report=safe(j['report'])
if out.exists() or report.exists() or out==report or out.suffix!='.blend':raise ValueError('new outputs')
rows={}
angles=j.get('angles',[45,30,20,12,8])
if not 1<=len(angles)<=8 or any(not 3<=a<=89 for a in angles):raise ValueError('angle budget')
for name in j['objects']:
 o=bpy.data.objects[name]
 if o.type!='MESH':raise ValueError('mesh expected')
 if o.data.users>1:o.data=o.data.copy()
 old=o.data.uv_layers.active.name if o.data.uv_layers.active else None
 candidates=[];best=None
 bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
 for a in angles:
  uv=o.data.uv_layers.new(name='ARK20_candidate_'+str(a));layer_name=uv.name;o.data.uv_layers.active_index=o.data.uv_layers.find(layer_name)
  bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT')
  bpy.ops.uv.smart_project(angle_limit=math.radians(a),island_margin=.02)
  bpy.ops.object.mode_set(mode='OBJECT');o.data.uv_layers.active_index=o.data.uv_layers.find(layer_name);r=check(o,j)
  candidates.append({'angle_deg':a,'pass':r['pass'],'overlaps':r.get('overlaps'),'degenerate':r.get('degenerate'),'density':r.get('texel_density')})
  if r['pass']:
   best=(layer_name,r);break
  o.data.uv_layers.remove(o.data.uv_layers[layer_name])
 if best:
  keep,r=best
  # New version keeps only verified layer: avoids Blender persistence of prior active layer.
  for other in [x.name for x in o.data.uv_layers if x.name!=keep]:
   o.data.uv_layers.remove(o.data.uv_layers[other])
  uv=o.data.uv_layers[0];uv.name='ARK20_verified';o.data.uv_layers.active_index=0;uv.active_render=True
  r=check(o,j)
  if not r['pass']:raise ValueError('active UV changed after selection')
  rows[name]={'pass':True,'candidates':candidates,'audit':r}
 else:
  if old:o.data.uv_layers.active_index=o.data.uv_layers.find(old)
  rows[name]={'pass':False,'candidates':candidates}
r={'pass':all(x['pass'] for x in rows.values()),'source_sha256':before,'objects':rows,'scope':'bounded Smart Project angle search with strict per-object single-tile overlap audit; no semantic seam guarantee'}
if r['pass']:
 bpy.ops.wm.save_as_mainfile(filepath=str(out),copy=True);r['output_sha256']=sha(out)
if sha(source)!=before:raise ValueError('source changed')
with report.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(json.dumps({k:v for k,v in r.items() if k!='objects'}))
if not r['pass']:sys.exit(1)
