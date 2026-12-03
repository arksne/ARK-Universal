"""Compare same-camera LOD render pairs, bind to final asset and manifest."""
import json
from ark_visual import safe,digest
from ark_quality3 import appearance_compare
def audit(root,asset,lod_report,profile):
 h=digest(safe(root,asset));r=json.loads(safe(root,lod_report).read_text(encoding='utf-8-sig'));p=json.loads(safe(root,profile).read_text(encoding='utf-8-sig'))
 if r.get('source_sha256')!=h or r.get('pass') is not True:raise ValueError('stale LOD manifest')
 if not p.get('required_views') or len(set(p['required_views']))!=len(p['required_views']) or not r.get('views') or len({v['id'] for v in r['views']})!=len(r['views']):raise ValueError('nonempty unique view evidence')
 rows=[]
 for v in r['views']:
  if v.get('asset_sha256')!=h:raise ValueError('view asset mismatch')
  for k in ['before','after']:
   if digest(safe(root,v[k]['file']))!=v[k]['sha256']:raise ValueError('view hash mismatch')
  rr=appearance_compare(root,v['before']['file'],v['after']['file'],**p.get('appearance_thresholds',{}));rows.append({'id':v['id'],**rr})
 return {'pass':set(p['required_views'])<=set(x['id'] for x in rows if x['pass']),'source_sha256':h,'profile_sha256':digest(safe(root,profile)),'views':rows,'scope':'LOD regression relative to existing scene, not film reference fidelity'}
