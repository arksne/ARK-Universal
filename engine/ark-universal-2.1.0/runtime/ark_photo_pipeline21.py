"""Single-call local photo-to-editable-sculpt workflow.
The shipped calibrated template is male realistic CC0; no automatic sex/identity inference."""
import json,shutil,re
from pathlib import Path
from ark_visual import safe,digest
from ark_anatomy21 import fit_body_photo,fit_head_photo,face_sculpt
ROOT=Path(__file__).resolve().parents[1]
def photo_sculpt(root,photo,kind,prefix,worker):
 if kind not in ('body','head','face') or not re.fullmatch('[a-zA-Z0-9_-]{1,48}',prefix):raise ValueError('kind/prefix')
 root=Path(root).resolve();src=safe(root,photo)
 # Dedicated folder, no overwriting existing model or audit outputs.
 d=safe(root,prefix);d.mkdir(exist_ok=False)
 photo_name='reference'+src.suffix.lower()
 if photo_name not in ('reference.jpg','reference.jpeg','reference.png','reference.webp'):raise ValueError('photo format')
 shutil.copyfile(src,d/photo_name)
 t=ROOT/'templates'/'anatomy_male_v1'
 if kind in ('body','head'):
  for n in ('template_front.png','template_geometry.json'):
   s=t/n
   p=d/n
   shutil.copyfile(s,p)
   if digest(p)!=digest(s):raise ValueError('template copy')
  args=dict(photo=photo_name,template_image='template_front.png',template_geometry='template_geometry.json',output='sculpt.obj',fit_data='fit_data.json',overlay_output='overlay.png')
  if kind=='body':r=fit_body_photo(d,**args,mask_output='mask.png')
  else:r=fit_head_photo(d,**args)
 else:r=face_sculpt(d,photo_name,'sculpt.obj','overlay.png','landmarks.json')
 def write(p,x):
  with p.open('x',encoding='utf8') as f:json.dump(x,f,indent=2,allow_nan=False)
 write(d/'fit_report.json',r)
 if not r['pass']:return {'pass':False,'stage':'fit','fit_report':prefix+'/fit_report.json','scope':'failed geometry gate; no accepted scene'}
 aim=[0,0,0] if kind!='head' else [0,-.03,1.54];scale={'body':2.15,'head':.35,'face':.25}[kind];distance=4 if kind=='body' else .8
 views=[{'id':id,'location':[aim[0]+x*distance,aim[1]+y*distance,aim[2]+z*distance],'aim':aim,'scale':scale,'file':id+'.png'} for id,x,y,z in [('front',0,-1,0),('threequarter',.65,-1,.12),('side',1,0,0)]]
 job={'kind':kind,'output':'sculpt.blend','report':'scene_report.json','views':views}
 job.update({'mesh':'sculpt.obj'} if kind=='face' else {'fit_data':'fit_data.json'})
 write(d/'scene_job.json',job)
 rr=worker(d,'photo_sculpt_scene',job='scene_job.json',timeout=120);write(d/'worker_receipt.json',rr)
 if not rr['pass']:return {'pass':False,'stage':'scene','fit_report':prefix+'/fit_report.json','receipt':prefix+'/worker_receipt.json'}
 s=json.loads((d/'scene_report.json').read_text(encoding='utf8'));h=digest(d/'sculpt.blend')
 if s['source_sha256']!=h:raise ValueError('scene hash mismatch')
 return {'pass':bool(s['pass']),'technical_pass':bool(s['pass']),'artistic_approval':False,'kind':kind,'photo_sha256':digest(src),'source_sha256':h,'scene':prefix+'/sculpt.blend','fit_report':prefix+'/fit_report.json','scene_report':prefix+'/scene_report.json','views':[{**x,'file':prefix+'/'+x['file']} for x in s['views']],'scope':'automatic supported adult template fit, not independently verified likeness; review required'}
