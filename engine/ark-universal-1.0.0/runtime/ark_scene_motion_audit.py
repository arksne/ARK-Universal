"""Read-only world-space contact proxy audit on a saved Blender file."""
import bpy,sys,json,math,hashlib
from pathlib import Path
p=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=p.parent;j=json.loads(p.read_text(encoding='utf-8-sig'));out=(root/j['output']).resolve()
if not out.is_relative_to(root) or out.exists():raise ValueError('new local report required')
s=bpy.context.scene;source=Path(bpy.data.filepath);rows=[]
for c in j['contacts']:
 a=bpy.data.objects[c['a']];b=bpy.data.objects[c['b']];tol=c.get('tolerance',.005);d=[];bad=[]
 for f in range(c['start'],c['end']+1):
  s.frame_set(f);bpy.context.view_layer.update()
  pa=a.matrix_world@__import__('mathutils').Vector(c.get('a_local',[0,0,0]));pb=b.matrix_world@__import__('mathutils').Vector(c.get('b_local',[0,0,0]));e=(pa-pb).length;d.append(e)
  if e>tol:bad.append(f)
 rows.append({'id':c['id'],'samples':len(d),'max_m':max(d),'rms_m':math.sqrt(sum(x*x for x in d)/len(d)),'violation_count':len(bad),'first_bad_frames':bad[:20],'pass':not bad})
r={'pass':all(x['pass'] for x in rows),'contacts':rows,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'scope':'explicit point anchors, not mesh collisions'}
out.write_text(json.dumps(r,indent=2));print(r)
if not r['pass']:sys.exit(1)
