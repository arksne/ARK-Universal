"""Pinned user-approved style benchmark. Separate semantic comparison from same-camera pixel regression."""
import json,hashlib
from pathlib import Path
from ark_character21 import safe,digest,_file,_image
BASELINE_DIR=Path(__file__).resolve().parents[1]/'visual-baseline-v001'
BASELINE_SHA='9c6d00da84464431510e0660b98e39e6acd14250c03e4570c0b0283682589f01'
REQUIRED={
 'hero_24':('silhouette','motorcycle','pose_contact','head_fire','wheel_fire','lighting','materials'),
 'hero_168':('silhouette','motorcycle','pose_contact','head_fire','wheel_fire'),
 'skull_front':('cranial_anatomy','orbital_shape','dentition','bone_surface'),
 'skull_3q':('cranial_anatomy','mandible','dentition','bone_surface','head_fire'),
 'jacket_3q':('jacket_cut','joint_folds','leather_surface','hardware','lighting')}
def _load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def baseline():
 p=BASELINE_DIR/'fullfx_baseline.json'
 if digest(p)!=BASELINE_SHA:raise ValueError('pinned baseline manifest changed')
 b=_load(p)
 if b.get('pass') is not True or b['renderer']!='BLENDER_EEVEE' or set(x['id'] for x in b['views'])!=set(REQUIRED):raise ValueError('baseline invalid')
 if digest(Path(b['source_path']))!=b['source_sha256']:raise ValueError('baseline source changed')
 for q in b['views']:_image(BASELINE_DIR,q)
 return b
def character_visual_gate(root,asset,render_manifest,reviews):
 """Feature-by-feature quality floor against actual reviewed EEVEE baseline. Not automatic image semantics."""
 b=baseline();ap=_file(root,asset);m=_load(_file(root,render_manifest));errors=[]
 if m.get('pass') is not True or m.get('source_sha256')!=asset['sha256'] or Path(m.get('source_path','')).resolve()!=ap.resolve():errors.append('candidate manifest not bound to exact asset')
 if asset['sha256']==b['source_sha256']:errors.append('baseline asset cannot be submitted as a new character')
 if m.get('renderer')!='BLENDER_EEVEE':errors.append('wrong renderer')
 if m.get('settings')!=b['settings']:errors.append('EEVEE benchmark settings differ')
 views={};bviews={q['id']:q for q in b['views']}
 for q in m.get('views',[]):
  try:
   _image(root,q)
   if q['id'] in views or q['id'] not in REQUIRED:raise ValueError('duplicate or unknown view')
   if q['sha256'] in {x['sha256'] for x in bviews.values()}:raise ValueError('baseline image reused as candidate')
   if q.get('camera',{}).get('resolution')!=bviews[q['id']]['camera']['resolution']:raise ValueError('different benchmark resolution')
   if q.get('kind')!=bviews[q['id']]['kind']:raise ValueError('view kind mismatch')
   views[q['id']]=q
  except (ValueError,KeyError) as e:errors.append(str(e))
 if set(views)!=set(REQUIRED):errors.append('missing required views')
 if len({q['sha256'] for q in views.values()})!=len(views):errors.append('same render reused across views')
 # Explicit evidence for every mandatory aspect, with both image hashes.
 idx={};rows=[]
 for q in reviews:
  k=(q.get('view'),q.get('aspect'))
  if k in idx or k[0] not in REQUIRED or k[1] not in REQUIRED[k[0]]:errors.append('duplicate or unknown observation '+str(k))
  idx[k]=q
 for view,aspects in REQUIRED.items():
  for aspect in aspects:
   q=idx.get((view,aspect),{});status=q.get('status','unverified')
   ok=status in ('equal','better') and len(str(q.get('observation','')).strip())>=20 and bool(str(q.get('reviewer','')).strip()) and q.get('reference_sha256')==bviews[view]['sha256'] and q.get('candidate_sha256')==views.get(view,{}).get('sha256') and q.get('asset_sha256')==asset['sha256']
   rows.append({'view':view,'aspect':aspect,'pass':bool(ok),'status':status,'observation':q.get('observation','')})
   if not ok:errors.append('visual regression or unverified: '+view+' / '+aspect)
 return {'pass':not errors,'source_sha256':asset['sha256'],'baseline_sha256':BASELINE_SHA,'asset':asset,'render_manifest':render_manifest,'reviews':reviews,'rows':rows,'errors':errors,'scope':'human/agent-authored visual comparison of distinct models; no automatic semantic judgment or film fidelity. Separate same-camera compare_rgb gate for optimization.'}
