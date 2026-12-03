"""Verify exact authored effect content between two saved scenes; no edits."""
import bpy,sys,json,hashlib,math
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def val(x):
 if isinstance(x,(str,float,int,bool)):return x
 try:return [val(y) for y in x]
 except:return str(x)
def node_sig(m):
 if not m:return None
 t=m.node_tree
 if not t:return {'name':m.name,'diffuse':val(m.diffuse_color)}
 return {'name':m.name,'nodes':sorted([{'name':n.name,'type':n.bl_idname,'inputs':[(s.identifier,val(s.default_value)) for s in n.inputs if hasattr(s,'default_value') and not s.is_linked],'operation':getattr(n,'operation',None),'attribute_name':getattr(n,'attribute_name',None),'noise_dimensions':getattr(n,'noise_dimensions',None),'ramp':[(e.position,val(e.color)) for e in n.color_ramp.elements] if hasattr(n,'color_ramp') else None} for n in t.nodes],key=lambda x:x['name']),'links':sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in t.links)}
def snap(path):
 bpy.ops.wm.open_mainfile(filepath=str(path),use_scripts=False)
 bpy.context.scene.frame_set(j.get('frame',24));bpy.context.view_layer.update()
 rows={};cache=set()
 for o in bpy.data.collections['VFX'].objects:
  d=o.data;g=None
  if o.type=='VOLUME':
   file=Path(bpy.path.abspath(d.filepath));cache.add(str(file))
   if not file.is_file():raise ValueError('missing VDB '+str(file))
   g={'file':str(file),'offset':d.frame_offset,'start':d.frame_start,'duration':d.frame_duration,'mode':d.sequence_mode,'sequence':d.is_sequence}
  elif o.type=='MESH':
   x=hashlib.sha256()
   for v in d.vertices:x.update(str(tuple(v.co)).encode())
   for f in d.polygons:x.update(str(tuple(f.vertices)).encode())
   g={'mesh_hash':x.hexdigest()}
  rows[o.name]={'type':o.type,'parent':o.parent.name if o.parent else None,'bone':o.parent_bone,'matrix':val(o.matrix_basis),'parent_inverse':val(o.matrix_parent_inverse),'hide_render':o.hide_render,'geometry':g,'materials':[node_sig(m) for m in d.materials] if d and hasattr(d,'materials') else []}
 return rows,sorted(cache)
src=safe(j['reference']);cand=safe(j['candidate']);out=safe(j['report'])
if out.exists():raise ValueError('new output')
h=sha(cand);a,ac=snap(src);b,bc=snap(cand)
diff=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
r={'pass':not diff and ac==bc and len(a)==51,'input_sha256':sha(src),'source_sha256':h,'effects':len(b),'volumes':sum(v['type']=='VOLUME' for v in b.values()),'changed_objects':diff,'changed_fields':{k:[f for f in a.get(k,{}) if a[k].get(f)!=b.get(k,{}).get(f)] for k in diff},'comparison_frame':j.get('frame',24),'cache_sources':bc,'scope':'authored local transforms, effect mesh geometry, material node graph and VDB sequence settings; not animation-render equivalence'}
with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
