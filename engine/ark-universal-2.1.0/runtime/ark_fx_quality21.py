"""Full-frame RGB and mandatory local effect-region checks; not a silhouette-only gate."""
import cv2,numpy as np,json
from skimage.metrics import structural_similarity
from ark_visual import safe,digest
def read(root,n):
 a=cv2.imdecode(np.fromfile(safe(root,n),dtype=np.uint8),cv2.IMREAD_COLOR)
 if a is None or a.size>24_000_000:raise ValueError('image')
 return a
def compare_rgb(root,reference,candidate,regions,min_ssim=.985,max_mean_delta=2.0,max_p95_delta=7.0,max_fire_loss=.05):
 a=read(root,reference);b=read(root,candidate)
 if a.shape!=b.shape or not regions:raise ValueError('aligned RGB with explicit regions required')
 rows=[]
 for r in [{'id':'full_frame','rect':[0,0,a.shape[1],a.shape[0]]}]+regions:
  x,y,w,h=map(int,r['rect'])
  if min(x,y)<0 or min(w,h)<7 or x+w>a.shape[1] or y+h>a.shape[0]:raise ValueError('ROI')
  aa=a[y:y+h,x:x+w];bb=b[y:y+h,x:x+w]
  A=cv2.cvtColor(aa.astype(np.float32)/255,cv2.COLOR_BGR2LAB);B=cv2.cvtColor(bb.astype(np.float32)/255,cv2.COLOR_BGR2LAB)
  de=np.linalg.norm(A-B,axis=2);ssim=float(structural_similarity(aa,bb,channel_axis=2,data_range=255))
  # warm bright pixels as an additional check for the authored fire regions
  def fire(im):return (im[:,:,2]>145)&(im[:,:,2].astype(float)>1.22*im[:,:,0])&(im[:,:,1]>65)
  fa,fb=fire(aa),fire(bb)
  warm_ref,warm_cand=int(fa.sum()),int(fb.sum())
  # An empty reference has no area to lose, but cannot verify a required effect.
  area_loss=max(0,warm_ref-warm_cand)/warm_ref if warm_ref else 0.
  fire_iou=float((fa&fb).sum()/max(1,(fa|fb).sum()))
  row={'id':r['id'],'ssim':ssim,'mean_delta_e':float(de.mean()),'p95_delta_e':float(np.percentile(de,95)),'warm_pixels_reference':warm_ref,'warm_pixels_candidate':warm_cand,'warm_area_loss':area_loss,'warm_iou':fire_iou}
  row['pass']=ssim>=min_ssim and row['mean_delta_e']<=max_mean_delta and row['p95_delta_e']<=max_p95_delta and (not r.get('fire') or (warm_ref>0 and area_loss<=max_fire_loss and fire_iou>=.9))
  rows.append(row)
 return {'pass':all(r['pass'] for r in rows),'reference_sha256':digest(safe(root,reference)),'candidate_sha256':digest(safe(root,candidate)),'regions':rows,'scope':'same camera and frame RGB regression; fire warm mask is heuristic, not semantic segmentation'}
def fx_gate(root,manifest,asset,regions,required_frames):
 m=json.loads(safe(root,manifest).read_text(encoding='utf-8-sig'));h=digest(safe(root,asset))
 if m.get('pass') is not True or m['source_sha256']!=h:raise ValueError('stale manifest')
 if not required_frames or len(set(required_frames))!=len(required_frames) or not regions:raise ValueError('nonempty unique required frames and regions')
 if not m['baseline'] or len(m['baseline'])!=len(m['shared']) or len({x['frame'] for x in m['baseline']})!=len(m['baseline']):raise ValueError('paired unique frames required')
 rows=[];gpu=[]
 def pair(a,b):
  for x in [a,b]:
   if digest(safe(root,x['file']))!=x['sha256']:raise ValueError('render hash mismatch')
  return {'frame':a['frame'],**compare_rgb(root,a['file'],b['file'],regions)}
 for a,b in zip(m['baseline'],m['shared']):
  if a['frame']!=b['frame']:raise ValueError('different frame')
  rows.append(pair(a,b))
 for b in m.get('eevee',[]):
  a=next(a for a in m['baseline'] if a['frame']==b['frame']);gpu.append(pair(a,b))
 times=[b['seconds']/max(.0001,a['seconds']) for a,b in zip(m['baseline'],m['shared'])]
 return {'pass':set(required_frames)<=set(r['frame'] for r in rows if r['pass']),'source_sha256':h,'views':rows,'eevee_comparison':gpu,'time_ratio_shared_to_baseline':times,'scope':'quality gate separate from measured performance; no GPU candidate accepted on quality failure'}
