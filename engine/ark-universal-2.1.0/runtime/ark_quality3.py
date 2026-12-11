"""Aligned image appearance and project-bound final acceptance."""
import json,cv2,numpy as np
from ark_visual import safe,digest,metric
def read_rgba(root,name):
 a=cv2.imdecode(np.fromfile(safe(root,name),dtype=np.uint8),cv2.IMREAD_UNCHANGED)
 if a is None or a.ndim!=3 or a.shape[2]!=4 or a.size>32_000_000:raise ValueError('aligned RGBA images required')
 return a

def _channel_max(im):
 if im.dtype not in (np.uint8,np.uint16):raise ValueError('appearance comparison requires unsigned 8- or 16-bit channels')
 return np.iinfo(im.dtype).max

def foreground_mask(im):
 return im[:,:,3]>_channel_max(im)//2

def image_lab(im):
 return cv2.cvtColor(im[:,:,:3].astype(np.float32)/_channel_max(im),cv2.COLOR_BGR2LAB)

def appearance_compare(root,reference,candidate,min_iou=.95,max_edge_px=3,max_delta_e=8,max_bad_fraction=.12):
 a,b=read_rgba(root,reference),read_rgba(root,candidate)
 if a.shape!=b.shape:raise ValueError('image shapes differ')
 am=foreground_mask(a);bm=foreground_mask(b)
 if not am.any() or not bm.any() or not (am&bm).any():raise ValueError('empty masks')
 r=metric(am,bm)
 e=np.linalg.norm(image_lab(a)[am&bm]-image_lab(b)[am&bm],axis=1)
 r.update(mean_delta_e=float(e.mean()),p95_delta_e=float(np.percentile(e,95)),bad_fraction=float((e>max_delta_e).mean()))
 r['pass']=bool(r['iou']>=min_iou and r['edge_p95_px']<=max_edge_px and r['bad_fraction']<=max_bad_fraction)
 return {**r,'reference_sha256':digest(safe(root,reference)),'candidate_sha256':digest(safe(root,candidate)),'scope':'aligned same-light RGB Lab delta E76 and silhouettes, not semantic material recognition'}
def lineage_gate(root,profile,asset,stages,review):
 """Fixed stage roles; the final scene must be the one measured by each terminal audit."""
 p=json.loads(safe(root,profile).read_text(encoding='utf-8-sig'));actual=digest(safe(root,asset));issues=[]
 if not p.get('parts') or not p.get('required_views') or not p.get('clips'):raise ValueError('nonempty fixed profile required')
 for seq in [[q['id'] for q in p['parts']],p['required_views'],[q['id'] for q in p['clips']]]:
  if len(seq)!=len(set(seq)):raise ValueError('duplicate profile id')
 ph=digest(safe(root,profile));appearance_hashes={}
 required=['geometry','motion','appearance','inventory','review']
 ids=[x['role'] for x in stages]
 if len(ids)!=len(set(ids)):raise ValueError('duplicate stage role')
 by={x['role']:x for x in stages}
 for role in required:
  if role=='review':continue
  if role not in by:issues.append('missing '+role);continue
  x=by[role];rp=safe(root,x['report']);r=json.loads(rp.read_text(encoding='utf-8-sig'))
  if digest(rp)!=x['sha256'] or r.get('pass') is not True or r.get('source_sha256')!=actual:issues.append('failed or stale '+role)
  if role in ('inventory','motion','appearance') and r.get('profile_sha256')!=ph:issues.append(role+' profile mismatch')
  if role=='inventory':
   for q in p['parts']:
    if q['id'] not in r.get('parts',{}) or not r['parts'][q['id']].get('pass'):issues.append('missing part '+q['id'])
  if role=='appearance':
   appearance_hashes={x['id']:x['candidate_sha256'] for x in r.get('views',[]) if x.get('pass') and 'candidate_sha256' in x}
   if not set(p['required_views'])<=set(x['id'] for x in r.get('views',[]) if x.get('pass')):issues.append('missing appearance views')
  if role=='motion':
   if not set(x['id'] for x in p['clips'])<=set(x['id'] for x in r.get('clips',[]) if x.get('pass')):issues.append('missing motion clips')
 rr=json.loads(safe(root,review).read_text(encoding='utf-8-sig'))
 if rr.get('source_sha256')!=actual or rr.get('pass') is not True:issues.append('review rejected or stale')
 if not str(rr.get('reviewer','')).strip():issues.append('reviewer missing')
 reviewed=set()
 for x in rr.get('views',[]):
  if x.get('severity') in ('major','critical'):issues.append(x['id']+': '+x['note'])
  if x.get('severity') in ('pass','minor') and str(x.get('note','')).strip() and digest(safe(root,x['file']))==x['sha256']==appearance_hashes.get(x['id']):reviewed.add(x['id'])
 if not set(p['required_views'])<=reviewed:issues.append('missing accepted hash-matched reviewed views')
 return {'pass':not issues,'source_sha256':actual,'profile_sha256':digest(safe(root,profile)),'issues':issues,'scope':'fixed terminal roles tied to one saved file; profile authored and versioned; no automatic artistic approval'}
