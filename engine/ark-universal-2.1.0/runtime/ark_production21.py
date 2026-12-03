"""Content-addressed execution with explicit I/O contracts and fail-closed release matrix."""
import json,hashlib,os,inspect,uuid,shutil
from tempfile import TemporaryDirectory
from pathlib import Path
from ark_visual import safe,digest
CACHEABLE={'spring_track','template_fit','landmark_projection','joint_limits','retarget_local','support_balance','texture_budget','inverse_dynamics_planar','sculpt_strokes','multi_effector_ik','deformation_audit','compare_view'}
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
def _relative(root,name):
 if not isinstance(name,str) or not name or Path(name).is_absolute() or Path(name).drive or '..' in Path(name).parts:raise ValueError('relative job path required')
 p=safe(root,name)
 if p==root:raise ValueError('file path required')
 return p

def _replay(root,job,inputs,files,expected,run):
 # A writable checkpoint is NOT a trust anchor. Recompute in a disposable
 # workspace from snapshots of the declared input files, then compare bytes.
 with TemporaryDirectory(prefix='ark-cache-replay-') as td:
  scratch=Path(td).resolve()
  for n,h in inputs.items():
   src=_relative(root,n);dst=_relative(scratch,n)
   dst.parent.mkdir(parents=True,exist_ok=True)
   if src.stat().st_size>64*1024**2:raise ValueError('cache replay input budget')
   shutil.copyfile(src,dst)
   if digest(dst)!=h:raise ValueError('input changed during snapshot')
  for n in files:_relative(scratch,n).parent.mkdir(parents=True,exist_ok=True)
  result=run(job,scratch,False)
  if result.get('pass') is not True:raise ValueError('independent replay failed')
  for n in files:
   fresh=_relative(scratch,n)
   if not fresh.is_file() or digest(fresh)!=expected[n] or digest(_relative(root,n))!=expected[n]:raise ValueError('cache result differs from independent replay')
  if any(digest(_relative(root,n))!=h for n,h in inputs.items()):raise ValueError('input changed during replay')

def cached_graph(root,tasks,run,code_fingerprint,cancel_file=None):
 """Tasks declare all external inputs and file outputs. Cache receipts are untrusted; every hit is recomputed in a temporary workspace.
 Every generated path must include @KEY@, except receipt stored in cache. No shell operations.
 Dependency key bindings use @DEP:taskid@; downstream cache changes with upstream identity.
 """
 root=Path(root).resolve();cache=safe(root,'.ark21_cache');cache.mkdir(exist_ok=True)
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
   owned_lock=None
   try:
    t=substitute(t);inputs=t.get('inputs',[])
    if len(inputs)>32 or len(set(inputs))!=len(inputs) or len({_relative(root,n) for n in inputs})!=len(inputs):raise ValueError('input count/identity')
    ih={n:digest(_relative(root,n)) for n in inputs}
    # receipt contract and input files are explicit; omitted dependencies are caller error.
    if t['operation'] not in CACHEABLE:raise ValueError('operation not in pure cache allowlist')
    if t['operation']=='compare_view' and (set(t['args'].get(k) for k in ('reference','candidate'))-set(inputs) or t['args'].get('overlay') not in t.get('artifacts',[])):raise ValueError('compare_view requires declared input files and overlay')
    if t['operation']!='compare_view' and (inputs or t.get('artifacts',[])):raise ValueError('pure operation does not use files')
    if t['operation']=='compare_view' and (len(inputs)!=2 or len(t.get('artifacts',[]))!=1):raise ValueError('compare_view exact file contract')
    if any('@KEY@' not in x for x in t.get('artifacts',[])):raise ValueError('artifact paths require @KEY@')
    key=hash_obj({'task':t,'input_hashes':ih,'dep_keys':{d:keys[d] for d in deps},'dep_outputs':{d:rows[d].get('outputs',{}) for d in deps},'code':code_fingerprint})[:32];keys[id]=key
    r=resolve(t,key);rp=cache/(key+'.report.json');cp=cache/(key+'.checkpoint.json')
    lock=cache/(key+'.lock')
    try:lock.mkdir()
    except FileExistsError:raise ValueError('cache key busy or stale lock; preserve evidence')
    owned_lock=lock
    files=[str(rp.relative_to(root))]+r.get('artifacts',[])
    paths={_relative(root,n) for n in files}
    if len(paths)!=len(files) or paths&{_relative(root,n) for n in inputs}:raise ValueError('duplicate or input/output alias')
    if any(_relative(root,n).is_relative_to(cache) for n in r.get('artifacts',[])):raise ValueError('artifact in reserved cache namespace')
    j={'operation':r['operation'],'args':r.get('args',{}),'output':str(rp.relative_to(root))}
    if cp.exists():
     old=json.loads(cp.read_text(encoding='utf8'))
     if old.get('pass') is True and old.get('key')==key and set(old['outputs'])==set(files) and all(safe(root,n).is_file() and digest(safe(root,n))==h for n,h in old['outputs'].items()):
      _replay(root,j,ih,files,old['outputs'],run)
      rows[id]={'pass':True,'status':'cache_hit','key':key,'outputs':old['outputs'],'replayed':True};continue
     raise ValueError('cache corruption: retain evidence, change output namespace or repair manually')
    if any(safe(root,n).exists() for n in files):raise ValueError('incomplete prior outputs; preserve and use new task revision')
    result=run(j,root,False)
    ok=result.get('pass') is True and all(safe(root,n).is_file() for n in files) and all(digest(_relative(root,n))==h for n,h in ih.items())
    hashes={n:digest(safe(root,n)) for n in files if safe(root,n).is_file()}
    row={'pass':ok,'status':'executed' if ok else 'failed','key':key,'outputs':hashes}
    atomic(cp,row);rows[id]=row
   except Exception as e:rows[id]={'pass':False,'status':'failed','error':str(e)}
   finally:
    if owned_lock is not None:owned_lock.rmdir()
 return {'pass':all(x['pass'] for x in rows.values()),'tasks':rows,'executed':sum(x['status']=='executed' for x in rows.values()),'cache_hits':sum(x['status']=='cache_hit' for x in rows.values()),'replayed':sum(x.get('replayed') is True for x in rows.values()),'scope':'every hit independently recomputed; no compute speedup claimed; trusted runtime, stable filesystem; cancellation between tasks; corrupted/incomplete results blocked'}
def release_gate(root,evidence,manifest_path):
 """Never promote a caller's report to verified. Fixed local probes are partial only."""
 canonical=Path(__file__).resolve().parents[1]/'REQUIREMENTS.json'
 if Path(manifest_path).resolve()!=canonical:raise ValueError('canonical release manifest required')
 manifest=json.loads(canonical.read_text(encoding='utf8'));req=manifest['requirements']
 from ark_release_checks import CONTRACTS, run_probe
 known={q['id'] for q in req}
 if len(req)!=34 or known!=set(CONTRACTS) or len(known)!=len(req) or any(q.get('required') is not True for q in req):raise ValueError('required manifest identity')
 if not isinstance(evidence,dict) or set(evidence)-known:raise ValueError('requirement IDs')
 rows=[]
 for q in req:
  e=evidence.get(q['id'],{});requested=e.get('status','open')
  if requested not in ('verified','partial','open','blocked'):raise ValueError('status')
  proof=[]
  for x in e.get('reports',[]):
   try:
    path=safe(root,x['file']);h=digest(path)
    r=json.loads(path.read_text(encoding='utf-8-sig'))
    proof.append({'file':x['file'],'sha256':h,'matches':h==x['sha256'],'claimed_pass':r.get('pass') is True,'trusted':False})
   except (OSError,ValueError,KeyError,TypeError,AttributeError):
    proof.append({'trusted':False,'matches':False,'error':'invalid submitted evidence'})
  contract=CONTRACTS[q['id']]
  check=run_probe(q['id'])
  status='partial' if check.get('pass') is True else 'blocked'
  rows.append({**q,'status':status,'requested_status':requested,'notes':'Independent bounded fixture only; full acceptance not implemented' if status=='partial' else 'Full independent acceptance verifier not implemented or probe failed','submitted_notes':e.get('notes',''),'proof':proof,'contract':contract,'independent_check':check})
 return {'pass':all(x['status']=='verified' for x in rows if x['required']),'version':manifest['version'],'manifest_sha256':digest(canonical),'counts':{s:sum(x['status']==s for x in rows) for s in ('verified','partial','open','blocked')},'requirements':rows,'scope':'fixed code-owned bounded probes; submitted evidence is diagnostic only; no full independent acceptance yet; trusted local runtime is not a cryptographic attestation'}
