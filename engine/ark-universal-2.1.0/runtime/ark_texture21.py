"""Apply a verified image-size plan only to an explicitly allowed packed image set in a new file."""
import bpy,sys,json,hashlib,math
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new outputs')
rows=[]
for q in j['images']:
 im=bpy.data.images[q['name']];w,h0=map(int,im.size);nw,nh=map(int,q['size'])
 if im.source!='FILE' or not im.packed_file or not (256<=nw<=w and 256<=nh<=h0) or abs(nw/nh-w/h0)>.01:raise ValueError('packed single-file image and aspect-preserving scale required')
 oldpath=im.filepath;cs=im.colorspace_settings.name
 # Unpack in memory only (remove packed data without writing a file), then scale and repack.
 im.scale(nw,nh);im.pack()
 if list(im.size)!=[nw,nh] or not im.packed_file or im.colorspace_settings.name!=cs:raise ValueError('image scale failure')
 rows.append({'name':im.name,'before':[w,h0],'after':[nw,nh],'color_space':cs,'before_estimate':w*h0*4*4/3,'after_estimate':nw*nh*4*4/3})
bpy.ops.wm.save_as_mainfile(filepath=str(out));oh=sha(out)
if sha(src)!=h:raise ValueError('source changed')
r={'pass':bool(rows) and sum(x['after_estimate'] for x in rows)<sum(x['before_estimate'] for x in rows),'input_sha256':h,'source_sha256':oh,'images':rows,'scope':'packed copy texture scaling; estimated RGBA8 mip memory only; normal maps need visual validation'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
