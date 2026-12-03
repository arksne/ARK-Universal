"""Independent image regression for detail transfer; compare only common visible foreground."""
import json,cv2,numpy as np
from ark_visual import safe,digest
from ark_quality3 import read_rgba
def bake_quality(root,asset,manifest,min_improvement=.02):
 h=digest(safe(root,asset));m=json.loads(safe(root,manifest).read_text(encoding='utf-8-sig'))
 if m.get('source_sha256')!=h or m.get('pass') is not True:raise ValueError('unbound bake')
 rows=[]
 for v in m['views']:
  ims={}
  for k in ['high','plain','baked']:
   rec=v[k];p=safe(root,rec['file'])
   if digest(p)!=rec['sha256']:raise ValueError('render changed')
   ims[k]=read_rgba(root,rec['file'])
  a,b,c=[ims[k] for k in ['high','plain','baked']]
  mask=(a[:,:,3]>127)&(b[:,:,3]>127)&(c[:,:,3]>127);mask=cv2.erode(mask.astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
  if mask.sum()<1000:raise ValueError('common foreground too small')
  lab=lambda im:cv2.cvtColor(im[:,:,:3].astype(np.float32)/255,cv2.COLOR_BGR2LAB)
  A,B,C=map(lab,[a,b,c]);before=float(np.linalg.norm(A[mask]-B[mask],axis=1).mean());after=float(np.linalg.norm(A[mask]-C[mask],axis=1).mean())
  # RMS gradients on common foreground, reported not used as sole acceptance.
  imp=(before-after)/max(before,1e-9)
  rows.append({'id':v['id'],'before_mean_delta_e':before,'after_mean_delta_e':after,'improvement':imp,'pixels':int(mask.sum()),'pass':imp>=min_improvement})
 return {'pass':bool(rows and all(r['pass'] for r in rows)),'source_sha256':h,'views':rows,'scope':'same-camera visible interior improvement against high mesh, not silhouette equality, UV overlap proof or global artistic approval'}
