"""Hash-bound staged acceptance; observations are supplied by a reviewer, never synthesized."""
import json
from ark_visual import safe,digest,image
def gate(root,stages,required_stages,required_views,asset,asset_sha256,views,observations,reviewer):
 actual=digest(safe(root,asset));issues=[];rows=[]
 if actual!=asset_sha256:issues.append('asset hash mismatch')
 if not required_stages or not required_views:raise ValueError('required stages and views')
 if len({s['id'] for s in stages})!=len(stages) or len({v['id'] for v in views})!=len(views):raise ValueError('duplicate stage/view')
 for s in stages:
  p=safe(root,s['report']);h=digest(p);r=json.loads(p.read_text(encoding='utf-8-sig'))
  ok=h==s['sha256'] and r.get('pass') is True and r.get('source_sha256')==actual
  rows.append({'id':s['id'],'pass':ok,'sha256':h})
  if not ok:issues.append('failed or unbound stage '+s['id'])
 for x in set(required_stages)-{s['id'] for s in stages}:issues.append('missing stage '+x)
 valid=set();view_hashes=set()
 for v in views:
  p=safe(root,v['file'])
  try:decodable=image(root,v['file']).size>0
  except (ValueError,OSError):decodable=False
  if decodable and digest(p)==v['sha256'] and v.get('asset_sha256')==actual and v['sha256'] not in view_hashes:
   valid.add(v['id']);view_hashes.add(v['sha256'])
  else:issues.append('stale view '+v['id'])
 for x in set(required_views)-valid:issues.append('missing view '+x)
 seen=set()
 for o in observations:
  if o['view'] not in valid or o.get('severity') not in ('pass','minor','major','critical') or not str(o.get('note','')).strip():raise ValueError('invalid review observation')
  seen.add(o['view'])
  if o['severity'] in ('major','critical'):issues.append(o['view']+': '+o['note'])
 if not str(reviewer).strip():issues.append('no reviewer')
 for x in set(required_views)-seen:issues.append('unreviewed view '+x)
 return {'pass':not issues,'status':'accepted' if not issues else 'blocked','source_sha256':actual,'stages':rows,'issues':sorted(issues),'scope':'reviewer-authored observations, hash binding and technical reports, not independent semantic judgment'}
