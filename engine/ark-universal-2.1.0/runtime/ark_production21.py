"""Content-addressed execution with explicit I/O contracts and fail-closed release matrix."""
import json,hashlib,os,inspect,uuid
from pathlib import Path
from ark_visual import safe,digest
def hash_obj(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()).hexdigest()
def atomic(p,x):
 t=p.with_name(p.name+'.tmp-'+uuid.uuid4().hex)
 with t.open('x',encoding='utf8') as f:json.dump(x,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
 os.replace(t,p)
def resolve(x,key):
 if isinstance(x,str):return x.replace('@KEY@',key)
 if isinstance(x,list):return [resolve(v,key) for v in x]
 if isinstance(x,dict):return {k:resolve(v,key) for k,v in x.items()}
 return x
def cached_graph(root,tasks,run,code_fingerprint,cancel_file=None):
 """Tasks declare all external inputs and file outputs. Cache reuses only hash-verified successes.
 Every generated path must include @KEY@, except receipt stored in cache. No shell operations.
 Dependency key bindings use @DEP:taskid@; downstream cache changes with upstream identity.
 """
 root=Path(root);cache=safe(root,'.ark21_cache');cache.mkdir(exist_ok=True)
 if not 1<=len(tasks)<=40 or len({t['id'] for t in tasks})!=len(tasks):raise ValueError('task count/identity')
 by={t['id']:t for t in tasks};rows={};keys={}
 def substitute(x):
  if isinstance(x,str):
   for k,v in keys.items():x=x.replace('@DEP:'+k+'@',v)
   if '@DEP:' in x:raise ValueError('unresolved dependency reference')
   return x
  if isinstance(x,list):return [substitute(v) for v in x]
  if isinstance(x,dict):return {k:substitute(v) for k,v in x.items()}
  return x
 pending=set(by)
 while pending:
  ready=sorted(k for k in pending if set(by[k].get('depends',[]))<=set(rows))
  if not ready:raise ValueError('dependency cycle or missing dependency')
  for id in ready:
   pending.remove(id);t=by[id];deps=t.get('depends',[])
   if any(not rows[d]['pass'] for d in deps):rows[id]={'pass':False,'status':'blocked'};continue
   if cancel_file and safe(root,cancel_file).exists():rows[id]={'pass':False,'status':'cancelled'};continue
   try:
    t=substitute(t);inputs=t.get('inputs',[])
    ih={n:digest(safe(root,n)) for n in inputs}
    # receipt contract and input files are explicit; omitted dependencies are caller error.
    if t['operation'] not in {'spring_track','template_fit','landmark_projection','joint_limits','retarget_local','support_balance','texture_budget','inverse_dynamics_planar','sculpt_strokes','multi_effector_ik','deformation_audit','compare_view'}:raise ValueError('operation not in pure cache allowlist')
    if t['operation']=='compare_view' and (set(t['args'].get(k) for k in ('reference','candidate'))-set(inputs) or t['args'].get('overlay') not in t.get('artifacts',[])):raise ValueError('compare_view requires declared input files and overlay')
    if any('@KEY@' not in x for x in t.get('artifacts',[])):raise ValueError('artifact paths require @KEY@')
    key=hash_obj({'task':t,'input_hashes':ih,'dep_keys':{d:keys[d] for d in deps},'dep_outputs':{d:rows[d].get('outputs',{}) for d in deps},'code':code_fingerprint})[:32];keys[id]=key
    r=resolve(t,key);rp=cache/(key+'.report.json');cp=cache/(key+'.checkpoint.json')
    files=[str(rp.relative_to(root))]+r.get('artifacts',[])
    if len(set(files))!=len(files):raise ValueError('duplicate outputs')
    if cp.exists():
     old=json.loads(cp.read_text(encoding='utf8'))
     if old.get('pass') is True and old.get('key')==key and set(old['outputs'])==set(files) and all(safe(root,n).is_file() and digest(safe(root,n))==h for n,h in old['outputs'].items()):
      rows[id]={'pass':True,'status':'cache_hit','key':key,'outputs':old['outputs']};continue
     raise ValueError('cache corruption: retain evidence, change output namespace or repair manually')
    if any(safe(root,n).exists() for n in files):raise ValueError('incomplete prior outputs; preserve and use new task revision')
    j={'operation':r['operation'],'args':r.get('args',{}),'output':str(rp.relative_to(root))}
    result=run(j,root,False)
    ok=result.get('pass') is True and all(safe(root,n).is_file() for n in files)
    hashes={n:digest(safe(root,n)) for n in files if safe(root,n).is_file()}
    row={'pass':ok,'status':'executed' if ok else 'failed','key':key,'outputs':hashes}
    atomic(cp,row);rows[id]=row
   except Exception as e:rows[id]={'pass':False,'status':'failed','error':str(e)}
 return {'pass':all(x['pass'] for x in rows.values()),'tasks':rows,'executed':sum(x['status']=='executed' for x in rows.values()),'cache_hits':sum(x['status']=='cache_hit' for x in rows.values()),'scope':'declared file inputs only; cooperative cancellation between tasks; corrupted/incomplete prior results intentionally blocked'}
def release_gate(root,evidence,manifest_path):
 """Immutable local manifest determines completeness; all statuses require evidence or blocker."""
 manifest=json.loads(Path(manifest_path).read_text(encoding='utf8'));req=manifest['requirements'];known={q['id'] for q in req}
 if len(known)!=len(req) or set(evidence)-known:raise ValueError('requirement IDs')
 rows=[];used=set()
 for q in req:
  e=evidence.get(q['id'],{});status=e.get('status','open');notes=e.get('notes','No evidence submitted');proof=[]
  if status not in ('verified','partial','open','blocked'):raise ValueError('status')
  for x in e.get('reports',[]):
   p=safe(root,x['file']);r=json.loads(p.read_text(encoding='utf-8-sig'))
   h=digest(p);bound=bool(q.get('operation')) and r.get('operation')==q['operation'] and r.get('requirement_id')==q['id'] and h not in used
   used.add(h)
   proof.append({'file':x['file'],'sha256':h,'matches':h==x['sha256'],'test_pass':r.get('pass') is True and bound,'scope_bound':bound})
  if status in ('verified','partial') and (not proof or not all(p['matches'] and p['test_pass'] for p in proof)):status='blocked';notes+='; missing or failing evidence'
  rows.append({**q,'status':status,'notes':notes,'proof':proof})
 return {'pass':all(x['status']=='verified' for x in rows if x['required']),'version':manifest['version'],'manifest_sha256':digest(Path(manifest_path)),'counts':{s:sum(x['status']==s for x in rows) for s in ('verified','partial','open','blocked')},'requirements':rows,'scope':'requirements not deleted; verified requires explicit scope-specific review, hash-valid evidence alone not sufficient for semantic proof'}
